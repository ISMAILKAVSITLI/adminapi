from fastapi import FastAPI, HTTPException, Response, Depends, Header
import requests
import os
import json
import secrets
from typing import Literal
from pydantic import BaseModel, Field
from app.securite import exiger_lecture, exiger_admin, WEBHOOK_SECRET
from app.netbox_client import creer_vm, changer_statut, supprimer_vm

DOCKER_API_URL = os.environ.get("DOCKER_API_URL", "http://127.0.0.1:2375")
session = requests.Session()

Image = Literal["nginx:alpine", "redis:alpine", "httpd:alpine"]


class ConteneurACreer(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,30}$", examples=["web1"])
    image: Image

class Alerte(BaseModel):
    alert: Literal["container_down"]
    container: str = Field(pattern=r"^[a-z][a-z0-9-]{1,30}$")

app = FastAPI(title="API d'administration de conteneurs")


@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/containers")
def get_containers(role: str = Depends(exiger_lecture)):
    reponse = session.get( 
            f"{DOCKER_API_URL}/containers/json",
            params={"all": "true", "filters": json.dumps({"label": ["adminapi.managed=true"]})},
            timeout=10,
        )
    
    reponse.raise_for_status()
    conteneurs = reponse.json()
    resultats = []
    for conteneur in conteneurs:
        nom = conteneur["Names"][0].lstrip("/")
        image = conteneur["Image"]
        etat = conteneur["State"]
        info = {"id": conteneur["Id"], "name": nom, "image": image, "state": etat}
        resultats.append(info)
    return resultats

@app.get("/containers/{identifiant}")
def lire(identifiant: str, role: str = Depends(exiger_lecture)):
    reponse = session.get(
        f"{DOCKER_API_URL}/containers/{identifiant}/json",
        timeout=10,
    )
    if reponse.status_code == 404:
        raise HTTPException(status_code=404, detail="Conteneur inconnu ou non géré par l'API")
    reponse.raise_for_status()
    conteneur = reponse.json()
    labels = conteneur["Config"]["Labels"] or {}
    if labels.get("adminapi.managed") != "true":
        raise HTTPException(status_code=404, detail="Conteneur non géré par l'API")
    nom = conteneur["Name"].lstrip("/")
    image = conteneur["Config"]["Image"]
    etat = conteneur["State"]["Status"]
    info = {"id": conteneur["Id"], "name": nom, "image": image, "state": etat}
    return info


@app.post("/containers", status_code=201)
def creer(demande: ConteneurACreer, role: str = Depends(exiger_admin)):
    corps = {"Image": demande.image, "Labels": {"adminapi.managed": "true"}}
    reponse = session.post(
        f"{DOCKER_API_URL}/containers/create",
        params={"name": demande.name},
        json=corps,
        timeout=10,
    )
    if reponse.status_code == 409:
        raise HTTPException(status_code=409, detail="Un conteneur porte déjà ce nom")
    reponse.raise_for_status()
    ident = reponse.json()["Id"]
    session.post(f"{DOCKER_API_URL}/containers/{ident}/start", timeout=10)
    creer_vm(demande.name)
    return lire(ident)

@app.post("/containers/{identifiant}/stop")
def arreter(identifiant: str, role: str = Depends(exiger_admin)):
    conteneur = lire(identifiant)
    reponse = session.post(
        f"{DOCKER_API_URL}/containers/{conteneur['id']}/stop",
        params={"t": 2},
        timeout=30,
    )
    if reponse.status_code == 304:
        raise HTTPException(status_code=409, detail="Le conteneur est déjà arrêté")
    reponse.raise_for_status()
    changer_statut(conteneur["name"], "offline")
    return lire(identifiant)


@app.post("/containers/{identifiant}/start")
def start(identifiant: str, role: str = Depends(exiger_admin)):
    conteneur = lire(identifiant)
    reponse = session.post(
        f"{DOCKER_API_URL}/containers/{conteneur['id']}/start",
        timeout=30,
    )
    if reponse.status_code == 304:
        raise HTTPException(status_code=409, detail="Le conteneur est déjà démarré")
    reponse.raise_for_status()
    changer_statut(conteneur["name"], "active")
    return lire(identifiant)


@app.delete("/containers/{identifiant}", status_code=204)
def supprimer(identifiant: str, role: str = Depends(exiger_admin)):
    conteneur = lire(identifiant)
    reponse = session.delete(
        f"{DOCKER_API_URL}/containers/{conteneur['id']}",
        params={"force": "true"},
        timeout=30,
    )
    reponse.raise_for_status()
    supprimer_vm(conteneur["name"])
    return Response(status_code=204)


@app.post("/webhooks/alerts", status_code=202)
def recevoir_alerte(alerte: Alerte, x_webhook_secret: str | None = Header(default=None)):
    if x_webhook_secret is None or not secrets.compare_digest(
        x_webhook_secret.encode(), WEBHOOK_SECRET.encode()
    ):
        raise HTTPException(status_code=401, detail="Secret de webhook absent ou faux")

    conteneur = lire(alerte.container)

    if conteneur["state"] == "running":
        return {"status": "ignoree", "container": conteneur["name"]}

    reponse = session.post(
        f"{DOCKER_API_URL}/containers/{conteneur['id']}/start",
        timeout=30,
    )
    reponse.raise_for_status()
    changer_statut(conteneur["name"], "active")
    return {"status": "remediee", "container": conteneur["name"]}