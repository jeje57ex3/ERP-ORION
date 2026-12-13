# -*- coding: utf-8 -*-
"""Qui a le droit de régler ce qui engage l'entreprise entière.

CETTE RÈGLE EXISTAIT DÉJÀ DEUX FOIS, et c'est pourquoi ce fichier est ici
plutôt qu'une troisième copie dans la charte des courriels :

* `apps/website_shop_settings/permissions.py::shop_settings_access_required`
  — un décorateur qui lève `PermissionDenied` ;
* `apps/crm/views_campagnes.py::_est_administrateur` — une fonction qui rend
  un booléen, pour pouvoir afficher un message plutôt qu'une page 403.

**Les deux ne disent pas la même chose**, et c'est mesuré, pas supposé :
celle du CRM accepte aussi `user.profile.role in ('admin', 'superadmin')`,
celle de la boutique non. Un administrateur dont le rôle vit dans le profil
et non dans un `CompanyAccess` ouvre donc les campagnes et se fait refuser
la boutique. Ce fichier reprend **la version du CRM**, parce que c'est la
plus large des deux et qu'un écran de réglage doit s'ouvrir à qui gère déjà
les campagnes. Le décorateur de la boutique n'est pas touché : l'aligner
élargirait un accès, et ce n'est pas une décision à prendre en passant.

`views_campagnes.py` appelle désormais cette fonction, sans changement de
comportement : son code a été déplacé tel quel.
"""
from django.contrib import messages
from django.shortcuts import redirect


def est_administrateur_entreprise(request):
    """Vrai si cet utilisateur peut régler ce qui engage l'entreprise.

    Le superadmin de l'installation passe toujours. Pour les autres, on
    compare le **code** du rôle : filtrer `role__in=('admin', 'owner')`
    ferait lever à Django « Field 'id' expected a number but got 'admin' »
    — une erreur 500 pour tout non-superadmin. Le défaut a déjà été commis
    une fois dans ce dépôt.
    """
    utilisateur = getattr(request, 'user', None)
    if not (utilisateur and utilisateur.is_authenticated):
        return False
    if utilisateur.is_superuser:
        return True
    profil = getattr(utilisateur, 'profile', None)
    if profil and profil.role in ('admin', 'superadmin'):
        return True
    company = getattr(request, 'current_company', None)
    if company and hasattr(utilisateur, 'company_accesses'):
        return utilisateur.company_accesses.filter(
            company=company, role__code__in=('admin', 'owner'),
            is_active=True).exists()
    return False


def garde_entreprise(request, motif, repli='core:dashboard'):
    """Rend `(company, None)` si l'accès est permis, sinon `(None, reponse)`.

    UN MESSAGE, PAS UNE PAGE 403. Une erreur 403 sur un écran de réglage ne
    dit pas ce qu'il faut faire ; le cas le plus fréquent n'est d'ailleurs
    pas un refus de droits mais une entreprise non choisie, et là il n'y a
    rien à refuser — juste un choix à faire dans le sélecteur.
    """
    if not est_administrateur_entreprise(request):
        messages.error(request, motif)
        return None, redirect(repli)

    company = getattr(request, 'current_company', None)
    if company is None:
        messages.error(
            request, 'Choisissez une entreprise avant d’ouvrir cet écran : '
                     'ce réglage appartient à une entreprise.')
        return None, redirect('core:dashboard')
    return company, None
