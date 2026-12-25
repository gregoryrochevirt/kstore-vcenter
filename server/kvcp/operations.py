"""Opérations longues (provisionnement, déploiement) exécutées en tâche de fond, suivies par l'interface.

Chaque opération a un journal horodaté persisté en base : un redémarrage du service ne perd pas l'historique ; une
opération interrompue par un redémarrage est marquée « interrompue »."""
from __future__ import annotations

import json
import secrets
import threading
import time
import traceback

from . import store

_threads: dict[str, threading.Thread] = {}


class Op:
    def __init__(self, oid: str):
        self.id = oid

    def log(self, msg: str) -> None:
        r = store.q('SELECT journal FROM operation WHERE id=?', (self.id,))
        j = json.loads(r[0]['journal']) if r else []
        j.append({'t': time.time(), 'm': str(msg)[:2000]})
        store.x('UPDATE operation SET journal=? WHERE id=?', (json.dumps(j[-2000:], ensure_ascii=False), self.id))

    def etape(self, nom: str, progression: int | None = None) -> None:
        if progression is None:
            store.x('UPDATE operation SET etape=? WHERE id=?', (nom, self.id))
        else:
            store.x('UPDATE operation SET etape=?, progression=? WHERE id=?', (nom, int(progression), self.id))
        self.log(nom)


def lancer(type_: str, objet: str, acteur: str, vcenter: str, fn) -> str:
    oid = time.strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(3)
    store.x('INSERT INTO operation(id, type, objet, etat, etape, acteur, vcenter, cree_le) VALUES(?,?,?,?,?,?,?,?)',
            (oid, type_, objet, 'en_cours', 'démarrage', acteur, vcenter, time.time()))
    op = Op(oid)

    def run():
        try:
            res = fn(op)
            store.x("UPDATE operation SET etat='termine', progression=100, resultat=?, fin_le=? WHERE id=?",
                    (json.dumps(res or {}, ensure_ascii=False, default=str), time.time(), oid))
            store.audit(acteur, type_, objet, 'ok')
        except Exception as e:  # noqa: BLE001 — l'erreur est rendue telle quelle à l'utilisateur
            op.log('erreur : ' + str(e))
            op.log(traceback.format_exc(limit=6))
            store.x("UPDATE operation SET etat='echec', erreur=?, fin_le=? WHERE id=?", (str(e)[:2000], time.time(), oid))
            store.audit(acteur, type_, objet, 'echec', {'erreur': str(e)[:500]})
        finally:
            _threads.pop(oid, None)

    t = threading.Thread(target=run, name=f'op-{oid}', daemon=True)
    _threads[oid] = t
    t.start()
    return oid


def lire(oid: str) -> dict | None:
    r = store.q('SELECT * FROM operation WHERE id=?', (oid,))
    if not r:
        return None
    d = r[0]
    d['journal'] = json.loads(d['journal'] or '[]')
    d['resultat'] = json.loads(d['resultat']) if d.get('resultat') else None
    return d


def lister(limite: int = 200) -> list[dict]:
    """Opérations récentes ; le résultat est rendu sans les secrets de déploiement (lus seulement par l'accès
    administrateur, privilège Déployer)."""
    out = store.q('SELECT id, type, objet, etat, etape, progression, erreur, acteur, cree_le, fin_le, resultat '
                  'FROM operation ORDER BY cree_le DESC LIMIT ?', (limite,))
    for d in out:
        try:
            r = json.loads(d['resultat']) if d.get('resultat') else None
        except ValueError:
            r = None
        d['resultat'] = {k: v for k, v in r.items() if k != 'secret'} if isinstance(r, dict) else None
        d['acces_admin'] = isinstance(r, dict) and bool(r.get('secret'))   # accès administrateur consultable
    return out


def reprise_au_demarrage() -> None:
    store.x("UPDATE operation SET etat='interrompue', erreur='service redémarré pendant l''opération', fin_le=? "
            "WHERE etat='en_cours'", (time.time(),))
