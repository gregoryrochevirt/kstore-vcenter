"""Manifeste du remote plugin (plugin.json, vSphere Client SDK 8.0 / 9.0).

URI relatives au dossier du manifeste (/kvcp/). Une seule application d'interface (ui/index.html) : la vue est
choisie par le fragment (#/global, #/carte, …), comme dans les exemples du SDK."""
# manifestVersion / plugin.api.version : valeurs acceptées par le schéma du vSphere Client 8.0.3 (1.0.0, 1.0.1, 1.1.0, 1.2.0 ;
# les exemples « 1.0.0.0 » de la documentation sont refusés par la validation du client).
from __future__ import annotations

UI = 'ui/index.html#/'

T = {  # clé → (en-US, fr-FR)
    'plugin.name': ('kstore', 'kstore'),
    'global.label': ('kstore', 'kstore'),
    'carte.titre': ('kstore', 'kstore'),
    'vue.kstore': ('kstore', 'kstore'),
    'vue.pratiques': ('kstore host best practices', 'Bonnes pratiques hôte kstore'),
    'action.creer': ('New kstore Datastore...', 'Nouveau datastore kstore...'),
    'action.creer.titre': ('New kstore Datastore', 'Nouveau datastore kstore'),
    'action.deployer': ('Deploy kstore...', 'Déployer un kstore...'),
    'action.deployer.titre': ('Deploy kstore', 'Déployer un kstore'),
    'action.cluster': ('Deploy kstore HA Cluster...', 'Déployer un cluster kstore...'),
    'action.cluster.titre': ('Deploy kstore HA Cluster', 'Déployer un cluster kstore'),
    'action.pratiques': ('Apply kstore Best Practices...', 'Appliquer les bonnes pratiques kstore...'),
    'action.pratiques.titre': ('Apply kstore Host Best Practices', 'Appliquer les bonnes pratiques hôte kstore'),
    'action.agrandir': ('Expand kstore Datastore...', 'Agrandir le datastore kstore...'),
    'action.agrandir.titre': ('Expand kstore Datastore', 'Agrandir le datastore kstore'),
    'action.snapshot': ('Take kstore Snapshot...', 'Prendre un snapshot kstore...'),
    'action.snapshot.titre': ('Take kstore Snapshot', 'Prendre un snapshot kstore'),
    'action.presenter': ('Mount to All Cluster Hosts...', 'Monter sur tous les hôtes du cluster...'),
    'action.presenter.titre': ('Mount kstore Datastore to Hosts', 'Monter le datastore kstore sur les hôtes'),
    'action.supprimer': ('Delete kstore Datastore...', 'Supprimer le datastore kstore...'),
    'action.supprimer.titre': ('Delete kstore Datastore', 'Supprimer le datastore kstore'),
}

LOCALES = ['en-US', 'fr-FR']


def _i18n() -> dict:
    return {'locales': LOCALES, 'definitions': {k: {'en-US': v[0], 'fr-FR': v[1]} for k, v in T.items()}}


def _modal(id_: str, cle: str, vue: str, l: int, h: int) -> dict:
    return {'id': id_, 'labelKey': f'action.{cle}', 'icon': {'name': 'main'},
            'trigger': {'type': 'modal', 'uri': UI + vue, 'titleKey': f'action.{cle}.titre',
                        'accessibilityTitleKey': f'action.{cle}.titre', 'size': {'width': l, 'height': h}}}


def _vue(nav: str, cle: str, vue: str) -> dict:
    return {'navigationId': nav, 'labelKey': cle, 'uri': UI + vue}


def _calcul(pfx: str, avec_cluster: bool) -> dict:
    """Vues et actions d'un cluster (pfx « cl ») ou d'un hôte (pfx « h ») ; identifiants uniques dans le manifeste."""
    actions = [_modal(f'kvcp.{pfx}.creer', 'creer', 'action/creer', 900, 640), {'type': 'separator'},
               _modal(f'kvcp.{pfx}.deployer', 'deployer', 'action/deployer', 960, 680)]
    if avec_cluster:
        actions.append(_modal(f'kvcp.{pfx}.cluster', 'cluster', 'action/cluster', 960, 680))
    actions += [{'type': 'separator'}, _modal(f'kvcp.{pfx}.pratiques', 'pratiques', 'action/pratiques', 1000, 640)]
    return {
        'summary': {'views': [{'id': f'kvcp.{pfx}.carte', 'titleKey': 'carte.titre', 'icon': {'name': 'main'},
                               'size': {'width': 'medium'}, 'uri': UI + 'carte'}]},
        'monitor': {'views': [_vue(f'kvcp.{pfx}.surveiller', 'vue.kstore', 'surveiller')]},
        'configure': {'views': [_vue(f'kvcp.{pfx}.configurer', 'vue.pratiques', 'pratiques')]},
        'menu': {'actions': actions},
    }


def manifeste() -> dict:
    datastore = {
        'summary': {'views': [{'id': 'kvcp.ds.carte', 'titleKey': 'carte.titre', 'icon': {'name': 'main'},
                               'size': {'width': 'medium'}, 'uri': UI + 'ds-carte'}]},
        'monitor': {'views': [_vue('kvcp.ds.surveiller', 'vue.kstore', 'datastore')]},
        'menu': {'actions': [_modal('kvcp.ds.agrandir', 'agrandir', 'action/agrandir', 640, 420),
                             _modal('kvcp.ds.snapshot', 'snapshot', 'action/snapshot', 600, 380),
                             _modal('kvcp.ds.presenter', 'presenter', 'action/presenter', 760, 460),
                             {'type': 'separator'},
                             _modal('kvcp.ds.supprimer', 'supprimer', 'action/supprimer', 640, 460)]},
    }
    return {
        'manifestVersion': '1.2.0',
        'requirements': {'plugin.api.version': '1.2.0'},
        'configuration': {'nameKey': 'plugin.name', 'icon': {'name': 'main'}},
        'global': {'view': {'navigationId': 'kvcp.global', 'uri': UI + 'global', 'navigationVisible': True}},
        'objects': {'ClusterComputeResource': _calcul('cl', True), 'HostSystem': _calcul('h', False),
                    'Datastore': datastore,
                    'VirtualMachine': {'monitor': {'views': [_vue('kvcp.vm.surveiller', 'vue.kstore', 'vm')]}}},
        'definitions': {'iconSpriteSheet': {'uri': 'assets/sprite.png', 'definitions': {'main': {'x': 0, 'y': 0}}},
                        'i18n': _i18n()},
    }
