"""Page Ports : générateur (contrôles des schémas), fichiers à jour, cohérence doc (ports.md, ports.html) ↔ page de
l'appliance (ports.json, composant Angular) ↔ pare-feu réel de l'appliance (nftables.conf, service systemd)."""
import importlib.util
import json
import pathlib
import re
from html.parser import HTMLParser

RACINE = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('schema_ports', RACINE / 'tools' / 'docs' / 'schema-ports.py')
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)

JSON = RACINE / 'ui' / 'src' / 'assets' / 'ports' / 'ports.json'


def test_generateur_controles():
    sorties, erreurs = G.produire()
    assert erreurs == []
    assert len(sorties) == 3 * 2 + 3


def test_fichiers_generes_a_jour():
    sorties, _ = G.produire()
    for chemin, contenu in sorties.items():
        assert chemin.read_text(encoding='utf-8') == contenu, f'{chemin} pas à jour : python3 tools/docs/schema-ports.py'


def _cle(source, destination, ports, proto):
    return (source.strip(), destination.strip(), re.sub(r'\s+', ' ', ports.strip()), proto.strip())


def _md_tableau(texte, titre):
    bloc = texte.split('## ' + titre, 1)[1].split('\n## ', 1)[0]
    lignes = [l for l in bloc.splitlines() if l.startswith('|')]
    entete = [c.strip() for c in lignes[0].strip('|').split('|')]
    out = []
    for l in lignes[2:]:
        cellules = [c.strip() for c in re.split(r'(?<!\\)\|', l.strip().strip('|'))]
        out.append(dict(zip(entete, cellules)))
    return out


def test_md_et_page_meme_tableau():
    d = json.loads(JSON.read_text(encoding='utf-8'))
    md = (RACINE / 'docs' / 'ports.md').read_text(encoding='utf-8')
    lignes = _md_tableau(md, 'Tableau des flux')
    assert len(lignes) == len(d['flux'])
    for l, f in zip(lignes, d['flux']):
        assert _cle(l['Source'], l['Destination'], l['Port'], l['Protocole']) == \
            _cle(f['source']['fr'], f['destination']['fr'], f['ports'], f['proto'])
        assert l['Sens (appliance)'] == f['sens']['fr']
        assert l['Obligatoire / optionnel'] == f['condition']['fr']


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.lang, self.cell, self.row, self.dans = [], None, None, None, 0

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == 'div' and a.get('class') == 'tab':
            self.lang = a.get('data-l')
        elif tag == 'table':
            self.tables.append((self.lang, []))
        elif tag == 'tr':
            self.row = []
        elif tag == 'td':
            self.cell = ''
        elif tag == 'br' and self.cell is not None:
            self.cell += ', '

    def handle_endtag(self, tag):
        if tag == 'td':
            self.row.append(self.cell)
            self.cell = None
        elif tag == 'tr' and self.row:
            self.tables[-1][1].append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data


def test_html_et_page_meme_tableau():
    d = json.loads(JSON.read_text(encoding='utf-8'))
    p = _Tables()
    p.feed((RACINE / 'docs' / 'ports.html').read_text(encoding='utf-8'))
    for lang in ('fr', 'en'):
        flux = [t for l, t in p.tables if l == lang][0]
        assert len(flux) == len(d['flux'])
        for r, f in zip(flux, d['flux']):
            assert _cle(*r[:4]) == _cle(f['source'][lang], f['destination'][lang], f['ports'], f['proto'])


def test_page_angular_lit_les_fichiers_generes():
    c = (RACINE / 'ui' / 'src' / 'app' / 'partage' / 'ports.component.ts').read_text(encoding='utf-8')
    assert "'assets/ports/' + c" in c and "this.url('ports.json')" in c
    d = json.loads(JSON.read_text(encoding='utf-8'))
    for s in d['schemas']:
        for lang in ('fr', 'en'):
            assert (JSON.parent / f'{s["fichier"]}-{lang}.svg').is_file()
    a = (RACINE / 'ui' / 'src' / 'app' / 'vues' / 'appliance.component.ts').read_text(encoding='utf-8')
    assert a.count('<kvcp-ports') == 2          # onglet Ports et page sans connexion


def test_pare_feu_appliance_coherent():
    d = json.loads(JSON.read_text(encoding='utf-8'))
    nft = (RACINE / 'appliance' / 'nftables.conf').read_text()
    tcp_ouverts = set(re.findall(r'tcp dport (\d+) accept', nft))
    entrants = {f['ports'] for f in d['flux'] if f['sens']['fr'] == 'entrant' and f['proto'] == 'TCP'}
    assert tcp_ouverts == entrants == {'443'}
    assert 'udp sport 67 udp dport 68 accept' in nft
    assert any(f['id'] == 'dhcp' and f['ports'] == '67 → 68' for f in d['flux'])
    assert 'policy drop' in nft
    unit = (RACINE / 'appliance' / 'systemd' / 'kstore-vcenter.service').read_text()
    assert '--port 443' in unit
    # pas de serveur SSH dans l'appliance
    assert 'openssh' not in (RACINE / 'appliance' / 'build-ova.sh').read_text()


def test_textes_bilingues_et_adresses_de_documentation():
    d = json.loads(JSON.read_text(encoding='utf-8'))
    vus = []

    def parcourir(o):
        if isinstance(o, dict) and set(o) == {'fr', 'en'}:
            vus.append(o)
            assert o['fr'].strip() and o['en'].strip()
        elif isinstance(o, dict):
            for v in o.values():
                parcourir(v)
        elif isinstance(o, list):
            for v in o:
                parcourir(v)
    parcourir(d)
    assert len(vus) > 100
    import ipaddress
    textes = [(RACINE / 'docs' / 'ports.md').read_text(), (RACINE / 'docs' / 'ports.html').read_text()]
    textes += [p.read_text() for p in JSON.parent.glob('*.svg')]
    doc = [ipaddress.ip_network(n) for n in ('192.0.2.0/24', '198.51.100.0/24', '203.0.113.0/24')]
    for t in textes:
        for a in re.findall(r'(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?:/\d+)?(?![\d.])', t):
            assert any(ipaddress.ip_network(a, strict=False).subnet_of(n) for n in doc), a


def test_schemas_tcp_udp_distincts():
    for p in JSON.parent.glob('schema-*.svg'):
        s = p.read_text()
        assert '.kp-udp { stroke: var(--kp-udp, #c25400); stroke-dasharray' in s
        assert '.kp-tcp { stroke: var(--kp-tcp, #0072a3); }' in s
        assert re.search(r'\d+/TCP<', s)
