import os
import requests

NETBOX_URL = os.environ.get("NETBOX_URL", "http://127.0.0.1:8080")

netbox = requests.Session()
netbox.headers["Authorization"] = f"Bearer {os.environ['NETBOX_TOKEN']}"
netbox.headers["Accept"] = "application/json"


def id_cluster():
    reponse = netbox.get(
        f"{NETBOX_URL}/api/virtualization/clusters/",
        params={"name": "docker-local"},
        timeout=10,
    )
    reponse.raise_for_status()
    return reponse.json()["results"][0]["id"]


def creer_vm(nom):
    reponse = netbox.post(
        f"{NETBOX_URL}/api/virtualization/virtual-machines/",
        json={"name": nom, "cluster": id_cluster(), "status": "active"},
        timeout=10,
    )
    reponse.raise_for_status()

def trouver_vm(nom):
    reponse = netbox.get(
        f"{NETBOX_URL}/api/virtualization/virtual-machines/",
        params={"name": nom, "cluster_id": id_cluster()},
        timeout=10,
    )
    reponse.raise_for_status()
    resultats = reponse.json()["results"]
    return resultats[0]["id"] if resultats else None



def changer_statut(nom, statut):
    id_vm = trouver_vm(nom)
    if id_vm is None:
        return
    reponse = netbox.patch(
        f"{NETBOX_URL}/api/virtualization/virtual-machines/{id_vm}/",
        json={"status": statut},
        timeout=10,
    )
    reponse.raise_for_status()


def supprimer_vm(nom):
    id_vm = trouver_vm(nom)
    if id_vm is None:
        return
    reponse = netbox.delete(
        f"{NETBOX_URL}/api/virtualization/virtual-machines/{id_vm}/",
        timeout=10,
    )
    reponse.raise_for_status()