"""Base SQLite locale : systèmes kstore, vCenter enregistrés, opérations, journal d'audit, politiques de snapshots
et leurs exécutions, historique de capacité, réglages."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time

from . import config

_local = threading.local()
SCHEMA = """
CREATE TABLE IF NOT EXISTS systeme(
  id TEXT PRIMARY KEY, nom TEXT NOT NULL, adresse TEXT NOT NULL, port INTEGER NOT NULL DEFAULT 443,
  empreinte TEXT NOT NULL, jeton TEXT NOT NULL, ajoute_par TEXT, ajoute_le REAL, version TEXT,
  vu_le REAL, etat TEXT, vm TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS systeme_adresse ON systeme(adresse, port);
CREATE TABLE IF NOT EXISTS vcenter(
  guid TEXT PRIMARY KEY, hote TEXT NOT NULL, port INTEGER NOT NULL DEFAULT 443, empreinte TEXT NOT NULL,
  nom TEXT, enregistre_le REAL, version_plugin TEXT);
CREATE TABLE IF NOT EXISTS operation(
  id TEXT PRIMARY KEY, type TEXT NOT NULL, objet TEXT, etat TEXT NOT NULL, etape TEXT, progression INTEGER DEFAULT 0,
  journal TEXT NOT NULL DEFAULT '[]', erreur TEXT, resultat TEXT, acteur TEXT, vcenter TEXT, cree_le REAL, fin_le REAL);
CREATE TABLE IF NOT EXISTS audit(
  t REAL NOT NULL, acteur TEXT, action TEXT NOT NULL, objet TEXT, resultat TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS politique(
  id TEXT PRIMARY KEY, systeme TEXT NOT NULL, datastore TEXT NOT NULL, nom_vc TEXT, frequence TEXT NOT NULL,
  heure TEXT NOT NULL DEFAULT '00:00', jour INTEGER NOT NULL DEFAULT 0, intervalle INTEGER NOT NULL DEFAULT 1,
  retention INTEGER NOT NULL, fuseau TEXT NOT NULL DEFAULT 'Europe/Paris', actif INTEGER NOT NULL DEFAULT 1,
  prochaine REAL, modifie_par TEXT, modifie_le REAL);
CREATE UNIQUE INDEX IF NOT EXISTS politique_ds ON politique(systeme, datastore);
CREATE TABLE IF NOT EXISTS execution(
  id INTEGER PRIMARY KEY AUTOINCREMENT, politique TEXT NOT NULL, t REAL NOT NULL, fin REAL, etat TEXT NOT NULL,
  snapshot TEXT, supprimes TEXT NOT NULL DEFAULT '[]', erreur TEXT);
CREATE INDEX IF NOT EXISTS execution_pol ON execution(politique, t);
CREATE TABLE IF NOT EXISTS snap_auto(
  politique TEXT NOT NULL, systeme TEXT NOT NULL, datastore TEXT NOT NULL, nom TEXT NOT NULL, cree_le REAL NOT NULL,
  PRIMARY KEY(systeme, datastore, nom));
CREATE TABLE IF NOT EXISTS capacite(
  t REAL NOT NULL, systeme TEXT NOT NULL, type TEXT NOT NULL, cle TEXT NOT NULL, total INTEGER, utilise INTEGER);
CREATE INDEX IF NOT EXISTS capacite_idx ON capacite(systeme, type, cle, t);
CREATE TABLE IF NOT EXISTS reglage(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bmc(id TEXT PRIMARY KEY, adresse TEXT NOT NULL, port INTEGER NOT NULL, empreinte TEXT NOT NULL,
  identifiants TEXT NOT NULL, famille TEXT, modele TEXT, serie TEXT, cree_par TEXT, cree_le REAL,
  UNIQUE(adresse, port));
CREATE TABLE IF NOT EXISTS media(jeton TEXT PRIMARY KEY, chemin TEXT NOT NULL, operation TEXT, expire REAL NOT NULL);
"""


def conn() -> sqlite3.Connection:
    c = getattr(_local, 'c', None)
    if c is None or getattr(_local, 'chemin', None) != config.DB:
        os.makedirs(os.path.dirname(config.DB), exist_ok=True)
        c = sqlite3.connect(config.DB, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript(SCHEMA)
        try:
            os.chmod(config.DB, 0o600)
        except OSError:
            pass
        _local.c, _local.chemin = c, config.DB
    return c


def q(sql: str, args: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def x(sql: str, args: tuple = ()) -> int:
    return conn().execute(sql, args).rowcount


def audit(acteur: str, action: str, objet: str = '', resultat: str = 'ok', detail: dict | None = None) -> None:
    x('INSERT INTO audit(t, acteur, action, objet, resultat, detail) VALUES(?,?,?,?,?,?)',
      (time.time(), acteur, action, objet, resultat, json.dumps(detail or {}, ensure_ascii=False)))


def reglage(cle: str, defaut=None):
    r = q('SELECT valeur FROM reglage WHERE cle=?', (cle,))
    return json.loads(r[0]['valeur']) if r else defaut


def regler(cle: str, valeur) -> None:
    x('INSERT INTO reglage(cle, valeur) VALUES(?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur',
      (cle, json.dumps(valeur)))
