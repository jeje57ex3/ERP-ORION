# -*- coding: utf-8 -*-
"""Pose le site SIÈCLE sur siecle.shop, rattaché à l'entreprise SIÈCLE.

POURQUOI UNE MIGRATION, ET NON UNE COMMANDE

L'exploitant n'a pas de terminal : une fonction d'administration qui en
exige un n'est pas administrable. Déposer le dossier du site dans le dépôt
ne suffit pas — il faut encore une ligne `Website` qui le désigne et un
`WebsiteDomain` qui l'attache au nom d'hôte, faute de quoi « siecle.shop »
arrive sur l'écran de connexion de l'ERP. La migration part avec la mise à
jour et pose les deux.

Tout reste modifiable depuis l'écran des sites et celui des domaines : la
migration amorce, elle ne verrouille rien.

CE QU'ELLE NE FAIT PAS

Elle ne crée AUCUNE entreprise. Créer une entreprise engage le
cloisonnement multi-entreprises, les modules activés et la facturation :
c'est une décision, pas un effet de bord d'une mise à jour. Sans
entreprise SIÈCLE en base, la migration ne fait donc rien — et le site se
crée alors en deux champs depuis l'écran des sites.

Elle ne pose NI DNS NI TUNNEL. Le nom d'hôte est accepté par Orion dès que
cette ligne existe (voir `HotesDesSitesMiddleware`), mais une requête
n'arrive jusqu'à Orion que si le DNS pointe vers le tunnel et que
l'ingress existe. Ces deux étapes se font depuis les écrans Cloudflare et
Tunnel, qui savent déjà les faire — les refaire ici dupliquerait une
logique réseau dans une migration, où rien ne peut la vérifier.
"""
from django.db import migrations

DOMAINE = 'siecle.shop'
SLUG = 'siecle-shop'
DOSSIER = 'siecle-shop'
NOM = 'SIÈCLE Paris'

#: Ce qui, dans le nom d'une entreprise, la désigne comme étant SIÈCLE.
#: Les deux graphies : la base peut porter l'une ou l'autre.
NOMS_DE_L_ENTREPRISE = ('siecle', 'siècle')


def _entreprise_siecle(Company, Website):
    """L'entreprise SIÈCLE, ou None.

    Par le NOM d'abord. À défaut, par le site SIÈCLE déjà en place : la
    boutique React « siecle » existe depuis longtemps et porte, elle, le
    bon rattachement. S'y raccrocher évite de créer le nouveau site sous
    une entreprise étrangère si quelqu'un a renommé la sienne.
    """
    for fragment in NOMS_DE_L_ENTREPRISE:
        trouvee = Company.objects.filter(name__icontains=fragment).first()
        if trouvee:
            return trouvee

    ancien = Website.objects.filter(slug='siecle').first()
    return ancien.company if ancien else None


def poser_le_site(apps, schema_editor):
    Company = apps.get_model('core', 'Company')
    Website = apps.get_model('websites', 'Website')
    WebsiteDomain = apps.get_model('websites', 'WebsiteDomain')

    entreprise = _entreprise_siecle(Company, Website)
    if entreprise is None:
        return

    site = Website.objects.filter(slug=SLUG).first()
    if site is None:
        site = Website.objects.create(
            company=entreprise,
            name=NOM,
            slug=SLUG,
            site_type='ecommerce',
            language='fr',
            currency='EUR',
            country='France',
            meta_title='SIÈCLE Paris',
            meta_description="Le vêtement comme langage. Collections, "
                             "ensembles et rendez-vous de la maison SIÈCLE.",
        )

    # Les champs qui font que le site est SERVI. Posés même sur une ligne
    # qui existait déjà : une mise à jour qui crée le site sans le publier
    # laisserait « siecle.shop » sur l'écran de connexion de l'ERP, ce
    # qu'on ne distingue pas d'une panne.
    site.dossier_statique = DOSSIER
    site.domain = DOMAINE
    site.is_active = True
    site.is_published = True
    site.status = 'published'
    site.save()

    # unique_together = ['website', 'domain'] : on cherche sur les deux, et
    # non sur le seul domaine, sinon un domaine déjà rattaché ailleurs
    # serait silencieusement déplacé.
    if not WebsiteDomain.objects.filter(domain=DOMAINE).exists():
        WebsiteDomain.objects.create(
            company=entreprise,
            website=site,
            domain=DOMAINE,
            full_domain=DOMAINE,
            domain_type='root',
            target_type='shop',
            # « active » parce que c'est ce statut qui fait résoudre le
            # site (`get_website_by_host`). « dns_verified » reste FAUX :
            # personne n'a encore vérifié le DNS, et l'écrire serait
            # affirmer une chose qu'aucune mesure ne soutient. L'écran de
            # diagnostic dira la vérité sur l'enregistrement réel.
            status='active',
            dns_verified=False,
            is_primary=True,
            is_active_flag=True,
            force_https=True,
            ssl_enabled=True,
            ssl_status='pending',
        )


def ne_rien_defaire(apps, schema_editor):
    """Irréversible, et c'est volontaire.

    Supprimer le site effacerait aussi ce que l'exploitant y aura réglé
    depuis les écrans — thème, menus, messages de contact reçus. Un retour
    en arrière laisse donc le site en place ; il se dépublie en une case à
    cocher si besoin.
    """


class Migration(migrations.Migration):

    dependencies = [
        ('websites', '0030_dossier_du_site_livre_en_fichiers'),
        ('core', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(poser_le_site, ne_rien_defaire),
    ]
