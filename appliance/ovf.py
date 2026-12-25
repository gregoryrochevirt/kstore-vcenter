#!/usr/bin/env python3
"""Descripteur OVF de l'appliance kstore vCenter Plugin : 2 vCPU, 4 Gio, EFI, contrôleur SCSI paravirtuel, carte
vmxnet3, propriétés de déploiement (ProductSection, transport com.vmware.guestInfo) lues au premier démarrage par
kvcp.premier. Usage : ovf.py --version <v> --vmdk <fichier> --capacite <octets> --sortie <fichier.ovf>"""
import argparse
import os
from xml.sax.saxutils import escape

PROPS = [  # clé, type, qualificatifs, mot de passe, libellé, description, catégorie, libellé EN, description EN, cat. EN
    ('kvcp.hostname', 'string', 'MaxLen(253)', False, 'Nom d\'hôte',
     'Nom d\'hôte (FQDN conseillé) ; il figure aussi dans le certificat du serveur.', 'Réseau',
     'Host name', 'Host name (FQDN recommended); it is also included in the server certificate.', 'Network'),
    ('kvcp.ip', 'string', 'MaxLen(43)', False, 'Adresse IPv4 / préfixe',
     'Exemple : 10.0.10.20/24. Vide : DHCP.', 'Réseau',
     'IPv4 address / prefix', 'Example: 10.0.10.20/24. Empty: DHCP.', 'Network'),
    ('kvcp.gateway', 'string', 'MaxLen(39)', False, 'Passerelle', 'Passerelle par défaut (adresse statique).', 'Réseau',
     'Gateway', 'Default gateway (static address).', 'Network'),
    ('kvcp.dns', 'string', 'MaxLen(255)', False, 'Serveurs DNS', 'Adresses séparées par des virgules.', 'Réseau',
     'DNS servers', 'Comma-separated addresses.', 'Network'),
    ('kvcp.domain', 'string', 'MaxLen(253)', False, 'Domaine de recherche', 'Domaine DNS de recherche.', 'Réseau',
     'Search domain', 'DNS search domain.', 'Network'),
    ('kvcp.ntp', 'string', 'MaxLen(255)', False, 'Serveurs NTP', 'Noms ou adresses séparés par des virgules.', 'Réseau',
     'NTP servers', 'Comma-separated names or addresses.', 'Network'),
    ('kvcp.admin_password', 'password', 'MinLen(12)', True, 'Mot de passe du compte admin',
     'Compte « admin » de la page d\'administration https://<adresse>/ (12 caractères minimum).', 'Appliance',
     'admin account password',
     '"admin" account of the administration page https://<address>/ (at least 12 characters).', 'Appliance'),
    ('kvcp.vcenter', 'string', 'MaxLen(253)', False, 'vCenter (facultatif)',
     'Nom DNS ou IP du vCenter où enregistrer le plugin, ex. vcenter.exemple.local (https:// accepté). Vide : '
     'enregistrement depuis la page d\'administration.', 'Enregistrement dans vCenter',
     'vCenter (optional)',
     'DNS name or IP of the vCenter where the plug-in is registered, e.g. vcenter.example.local (https:// '
     'accepted). Empty: registration from the administration page.', 'vCenter registration'),
    ('kvcp.vcenter_thumbprint', 'string', 'MaxLen(95)', False, 'Empreinte SHA-256 du certificat de vCenter (facultatif)',
     'Format AA:BB:… (64 chiffres hexadécimaux). Fournie et identique : enregistrement automatique au premier '
     'démarrage. Vide : la page d\'administration affiche le certificat du vCenter dès la connexion et demande '
     'confirmation (Oui / Non), sans rien ressaisir.', 'Enregistrement dans vCenter',
     'vCenter certificate SHA-256 thumbprint (optional)',
     'Format AA:BB:… (64 hexadecimal digits). Provided and matching: automatic registration at first boot. Empty: '
     'the administration page shows the vCenter certificate right after sign-in and asks for confirmation '
     '(Yes / No), with nothing to type again.', 'vCenter registration'),
    ('kvcp.vcenter_user', 'string', 'MaxLen(255)', False, 'Compte vCenter',
     'Compte autorisé à enregistrer une extension : rôle Administrateur, ou privilèges Extension.Register, '
     'Extension.Update et Extension.Unregister, à la racine du vCenter, propagés.', 'Enregistrement dans vCenter',
     'vCenter account',
     'Account allowed to register an extension: Administrator role, or the Extension.Register, Extension.Update '
     'and Extension.Unregister privileges, on the vCenter root, propagated.', 'vCenter registration'),
    ('kvcp.vcenter_password', 'password', 'MaxLen(255)', True, 'Mot de passe du compte vCenter',
     'Conservé chiffré dans l\'appliance jusqu\'à l\'enregistrement ; il reste lisible dans les propriétés vApp de '
     'la VM : changez ce mot de passe ensuite, ou laissez vide et enregistrez depuis la page d\'administration.',
     'Enregistrement dans vCenter',
     'vCenter account password',
     'Kept encrypted in the appliance until registration; it remains readable in the vApp properties of the VM: '
     'change this password afterwards, or leave it empty and register from the administration page.',
     'vCenter registration'),
]


def _msg(identifiant: str, texte: str) -> str:
    return f' ovf:msgid="{identifiant}">{escape(texte)}'


def ovf(v: str, vmdk: str, taille: int, cap: int) -> str:
    props = []
    en = []
    cat = None
    for i, (cle, typ, qual, mdp, lib, desc, c, lib_en, desc_en, c_en) in enumerate(PROPS):
        if c != cat:
            props.append(f'      <Category ovf:msgid="cat.{i}">{escape(c)}</Category>')
            en.append(f'    <Msg ovf:msgid="cat.{i}">{escape(c_en)}</Msg>')
            cat = c
        q = f' ovf:qualifiers="{qual}"' if qual else ''
        pw = ' ovf:password="true"' if mdp else ''
        props.append(f'      <Property ovf:key="{cle}" ovf:type="string" ovf:userConfigurable="true" ovf:value=""{q}{pw}>\n'
                     f'        <Label{_msg(cle + ".label", lib)}</Label>\n'
                     f'        <Description{_msg(cle + ".description", desc)}</Description>\n'
                     '      </Property>')
        en.append(f'    <Msg ovf:msgid="{cle}.label">{escape(lib_en)}</Msg>')
        en.append(f'    <Msg ovf:msgid="{cle}.description">{escape(desc_en)}</Msg>')
    chaines = '\n'.join(en)
    p = '\n'.join(props)
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<Envelope xml:lang="fr-FR" xmlns="http://schemas.dmtf.org/ovf/envelope/1" xmlns:ovf="http://schemas.dmtf.org/ovf/envelope/1"
 xmlns:rasd="http://schemas.dmtf.org/wbem/wscim/1/cim-schema/2/CIM_ResourceAllocationSettingData"
 xmlns:vssd="http://schemas.dmtf.org/wbem/wscim/1/cim-schema/2/CIM_VirtualSystemSettingData"
 xmlns:vmw="http://www.vmware.com/schema/ovf" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <References><File ovf:id="disque1" ovf:href="{os.path.basename(vmdk)}" ovf:size="{taille}"/></References>
  <DiskSection><Info>Disque virtuel</Info>
    <Disk ovf:diskId="vmdisk1" ovf:fileRef="disque1" ovf:capacity="{cap}" ovf:capacityAllocationUnits="byte"
     ovf:format="http://www.vmware.com/interfaces/specifications/vmdk.html#streamOptimized"/>
  </DiskSection>
  <NetworkSection><Info>Réseau</Info>
    <Network ovf:name="VM Network"><Description>Réseau d'administration (joignable par vCenter et les navigateurs)</Description></Network>
  </NetworkSection>
  <VirtualSystem ovf:id="kstore-vcenter">
    <Info>kstore vCenter Plugin {v}</Info>
    <Name>kstore-vcenter</Name>
    <ProductSection ovf:required="false">
      <Info>Propriétés de déploiement</Info>
      <Product>kstore vCenter Plugin</Product>
      <Vendor>kstore</Vendor>
      <Version>{v}</Version>
      <FullVersion>{v}</FullVersion>
      <ProductUrl>https://github.com/gregoryrochevirt/kstore-vcenter</ProductUrl>
{p}
    </ProductSection>
    <AnnotationSection ovf:required="false"><Info>Description</Info>
      <Annotation>kstore vCenter Plugin {v} : remote plugin du vSphere Client pour kstore. Administration : https://&lt;adresse&gt;/</Annotation>
    </AnnotationSection>
    <OperatingSystemSection ovf:id="96" ovf:version="11" vmw:osType="debian11_64Guest"><Info>Debian 13 (type invité Debian 11 64 bits : le type Debian 12 exige le matériel vmx-20, ESXi 8.0 ; vmx-19 garde ESXi 7.0 U2 et suivants)</Info></OperatingSystemSection>
    <VirtualHardwareSection ovf:transport="com.vmware.guestInfo"><Info>Matériel virtuel</Info>
      <System><vssd:ElementName>Virtual Hardware Family</vssd:ElementName><vssd:InstanceID>0</vssd:InstanceID>
        <vssd:VirtualSystemIdentifier>kstore-vcenter</vssd:VirtualSystemIdentifier><vssd:VirtualSystemType>vmx-19</vssd:VirtualSystemType></System>
      <Item><rasd:AllocationUnits>hertz * 10^6</rasd:AllocationUnits><rasd:Description>Processeurs virtuels</rasd:Description>
        <rasd:ElementName>2 processeurs virtuels</rasd:ElementName><rasd:InstanceID>1</rasd:InstanceID>
        <rasd:ResourceType>3</rasd:ResourceType><rasd:VirtualQuantity>2</rasd:VirtualQuantity></Item>
      <Item><rasd:AllocationUnits>byte * 2^20</rasd:AllocationUnits><rasd:Description>Mémoire</rasd:Description>
        <rasd:ElementName>4096 Mo de mémoire</rasd:ElementName><rasd:InstanceID>2</rasd:InstanceID>
        <rasd:ResourceType>4</rasd:ResourceType><rasd:VirtualQuantity>4096</rasd:VirtualQuantity></Item>
      <Item><rasd:Address>0</rasd:Address><rasd:ElementName>SCSI 0</rasd:ElementName><rasd:InstanceID>3</rasd:InstanceID>
        <rasd:ResourceSubType>VirtualSCSI</rasd:ResourceSubType><rasd:ResourceType>6</rasd:ResourceType></Item>
      <Item><rasd:AddressOnParent>0</rasd:AddressOnParent><rasd:ElementName>Disque 1</rasd:ElementName>
        <rasd:HostResource>ovf:/disk/vmdisk1</rasd:HostResource><rasd:InstanceID>4</rasd:InstanceID>
        <rasd:Parent>3</rasd:Parent><rasd:ResourceType>17</rasd:ResourceType></Item>
      <Item><rasd:AddressOnParent>7</rasd:AddressOnParent><rasd:AutomaticAllocation>true</rasd:AutomaticAllocation>
        <rasd:Connection>VM Network</rasd:Connection><rasd:ElementName>Carte réseau 1</rasd:ElementName>
        <rasd:InstanceID>5</rasd:InstanceID><rasd:ResourceSubType>VmxNet3</rasd:ResourceSubType>
        <rasd:ResourceType>10</rasd:ResourceType></Item>
      <vmw:Config ovf:required="false" vmw:key="firmware" vmw:value="efi"/>
      <vmw:Config ovf:required="false" vmw:key="bootOptions.efiSecureBootEnabled" vmw:value="false"/>
      <vmw:Config ovf:required="false" vmw:key="tools.syncTimeWithHost" vmw:value="false"/>
    </VirtualHardwareSection>
  </VirtualSystem>
  <Strings xml:lang="en-US">
{chaines}
  </Strings>
</Envelope>
'''


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', required=True)
    ap.add_argument('--vmdk', required=True)
    ap.add_argument('--capacite', type=int, required=True)
    ap.add_argument('--sortie', required=True)
    a = ap.parse_args()
    with open(a.sortie, 'w', encoding='utf-8') as f:
        f.write(ovf(a.version, a.vmdk, os.path.getsize(a.vmdk), a.capacite))
