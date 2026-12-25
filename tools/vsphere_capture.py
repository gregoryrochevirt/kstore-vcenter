#!/usr/bin/env python3
"""Captures du vSphere Client (Playwright, Chromium) : connexion SSO puis une page par argument.

Usage : vsphere_capture.py --vc <hôte> --out <dossier> [--theme light|dark] [--lang fr-FR|en-US] nom=url_relative[@attente] ...
  url_relative : chemin après https://<vc>/ui/ (ex. app/cluster;nav=h/urn:vmomi:...:guid/summary)
Identifiants : KVCP_VC_USER, KVCP_VC_PASSWORD (jamais en argument)."""
import argparse
import os
import sys

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument('--vc', required=True)
ap.add_argument('--out', required=True)
ap.add_argument('--theme', default=None)
ap.add_argument('--lang', default='fr-FR')
ap.add_argument('--state', default=None, help='fichier de session Playwright réutilisé')
ap.add_argument('--width', type=int, default=1600)
ap.add_argument('--height', type=int, default=1000)
ap.add_argument('--wait', type=int, default=8000)
ap.add_argument('pages', nargs='*')
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
VC = f'https://{a.vc}'


def connexion(pg):
    pg.goto(VC + '/ui/', wait_until='domcontentloaded', timeout=120000)
    pg.wait_for_selector('#username', timeout=120000)
    pg.fill('#username', os.environ['KVCP_VC_USER'])
    pg.fill('#password', os.environ['KVCP_VC_PASSWORD'])
    pg.click('#submit')
    pg.wait_for_url('**/ui/**', timeout=120000)
    pg.wait_for_timeout(8000)


with sync_playwright() as p:
    b = p.chromium.launch()
    kw = dict(ignore_https_errors=True, viewport={'width': a.width, 'height': a.height}, locale=a.lang)
    if a.state and os.path.exists(a.state):
        kw['storage_state'] = a.state
    ctx = b.new_context(**kw)
    pg = ctx.new_page()
    pg.goto(VC + '/ui/', wait_until='domcontentloaded', timeout=120000)
    pg.wait_for_timeout(3000)
    if pg.query_selector('#username'):
        connexion(pg)
        if a.state:
            ctx.storage_state(path=a.state)
    if a.theme:
        # préférence du thème de l'utilisateur (menu utilisateur → Changer de thème) : appliquée par le client
        pg.evaluate("""t => { try { localStorage.setItem('vsphere.theme', t) } catch (e) {} }""", a.theme)
    for spec in a.pages:
        nom, url = spec.split('=', 1)
        attente = a.wait
        if '@' in url.rsplit('/', 1)[-1]:
            url, attente = url.rsplit('@', 1)
            attente = int(attente)
        pg.goto(VC + '/ui/' + url, wait_until='domcontentloaded', timeout=120000)
        pg.wait_for_timeout(attente)
        pg.screenshot(path=os.path.join(a.out, nom + '.png'))
        print('capture', nom)
    b.close()
