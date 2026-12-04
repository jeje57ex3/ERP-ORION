from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.high_availability import identite, liaison, mesh_service, repartition
from apps.high_availability.connection import diagnose_node_connection
from apps.high_availability.forms import (
    OrionHAAdresseLocaleForm,
    OrionHALiaisonForm,
    OrionHAMeshForm,
    OrionHANodeForm,
    OrionHAPeerForm,
    OrionHAPoidsForm,
    OrionHARepartitionForm,
    OrionHASettingsForm,
)
from apps.high_availability.models import (
    OrionHANode,
    OrionHASettings,
    OrionHAReplicationStatus,
    OrionHAFailoverEvent,
    OrionHAClusterLock,
)
from apps.high_availability.permissions import super_admin_required
from apps.high_availability.services import (
    check_all_ha_nodes,
    count_healthy_secondaries,
    get_active_node,
    select_best_failover_target,
)
from apps.high_availability.failover import run_manual_failover_to_node
from apps.high_availability.takeover import precedence_order


@super_admin_required
def ha_settings_view(request):
    settings_obj = OrionHASettings.get_solo()

    if request.method == 'POST':
        form = OrionHASettingsForm(request.POST, instance=settings_obj)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.updated_by = request.user
            obj.save()
            messages.success(request, 'Paramètres haute disponibilité enregistrés.')
            return redirect('high_availability:admin_settings')
    else:
        form = OrionHASettingsForm(instance=settings_obj)

    return render(request, 'high_availability/admin_settings.html', {
        'form': form,
        'settings_obj': settings_obj,
        'nodes': OrionHANode.objects.all(),
        'active_node': get_active_node(),
        'healthy_secondaries': count_healthy_secondaries(),
        'cluster_lock': OrionHAClusterLock.get_lock(),
    })


@super_admin_required
def ha_nodes_view(request):
    return render(request, 'high_availability/admin_nodes.html', {
        'nodes': OrionHANode.objects.all().order_by('priority'),
        'precedence': precedence_order(),
    })


@super_admin_required
def ha_node_detail_view(request, pk):
    node = get_object_or_404(OrionHANode, pk=pk)
    diagnostic = None

    if request.method == 'POST' and request.POST.get('action') == 'test':
        # Le noeud est passe au diagnostic pour qu'il n'y voie pas son propre
        # identifiant comme deja pris.
        diagnostic = diagnose_node_connection(node.base_url, node=node)
        form = OrionHANodeForm(instance=node)
    elif request.method == 'POST':
        form = OrionHANodeForm(request.POST, instance=node)
        if form.is_valid():
            form.save()
            messages.success(request, 'Serveur Orion mis à jour.')
            return redirect('high_availability:admin_node_detail', pk=node.pk)
    else:
        form = OrionHANodeForm(instance=node)

    return render(request, 'high_availability/admin_node_detail.html', {
        'node': node,
        'form': form,
        'diagnostic': diagnostic,
    })


@super_admin_required
def ha_liaison_view(request):
    """Clé de liaison de ce serveur, et raccordement d'un autre.

    UNE SEULE PAGE POUR LES DEUX SENS, et c'est voulu. L'ancien module en
    avait trois — « Relier serveurs » pour la convention, « Raccorder » pour
    l'URL manuelle, « Réseau privé » pour les clés — et aucune ne disait ce
    qu'il fallait faire sur l'autre machine. Ici, le haut de la page porte ce
    qu'on COPIE, le bas ce qu'on COLLE.

    La fiche de ce serveur est créée au premier affichage : c'est ce qui
    remplace `manage.py ha_seed`, et c'est le seul moyen d'avoir une adresse
    locale sans passer par un terminal.
    """
    settings_obj = OrionHASettings.get_solo()
    liaison.assurer_fiche_locale()

    action = request.POST.get('action', '') if request.method == 'POST' else ''
    form = OrionHALiaisonForm()
    form_adresse = OrionHAAdresseLocaleForm(initial={
        'adresse': liaison.adresse_locale(settings_obj),
        'nom': (OrionHANode.objects.filter(
            node_id=identite.identifiant_local()).values_list('name', flat=True)
            .first() or ''),
    })
    compte_rendu = None

    if action == 'adresse':
        form_adresse = OrionHAAdresseLocaleForm(request.POST)
        if form_adresse.is_valid():
            liaison.assurer_fiche_locale(
                adresse=form_adresse.cleaned_data['adresse'],
                nom=form_adresse.cleaned_data.get('nom') or '',
            )
            messages.success(request, 'Adresse de ce serveur enregistrée.')
            return redirect('high_availability:admin_liaison')

    elif action == 'regenerer':
        settings_obj.regenerer_cle()
        messages.warning(
            request,
            'Clé de la grappe régénérée. Les serveurs déjà reliés ne '
            'répondront plus tant qu\'ils ne l\'auront pas reçue — par la '
            'réplication si elle fonctionne, par un nouveau jeton sinon.',
        )
        return redirect('high_availability:admin_liaison')

    elif action in ('tester', 'relier', 'rejoindre'):
        form = OrionHALiaisonForm(request.POST)
        if form.is_valid():
            adresse = form.cleaned_data['adresse']
            node_id = form.cleaned_data.get('node_id') or ''
            cle = form.cleaned_data['cle']

            if action == 'tester':
                # Éprouve SANS rien écrire, et avec la clé fournie plutôt que
                # celle de ce serveur : c'est tout l'intérêt du bouton avant
                # de s'engager.
                compte_rendu = {
                    'diagnostic': diagnose_node_connection(adresse, cle=cle),
                    'ok': None, 'detail': '', 'node': None,
                    'reseau_prive': None,
                }
            elif action == 'relier':
                compte_rendu = liaison.relier(adresse, node_id, cle, settings_obj)
                if compte_rendu['ok']:
                    messages.success(request, compte_rendu['detail'])
                    return redirect('high_availability:admin_nodes')
                messages.error(request, compte_rendu['detail'])
            else:
                try:
                    compte_rendu = liaison.rejoindre(
                        adresse, node_id, cle, settings_obj,
                    )
                except liaison.LiaisonRefusee as exc:
                    compte_rendu = None
                    messages.error(request, str(exc))
                else:
                    if compte_rendu['ok']:
                        messages.success(request, compte_rendu['detail'])
                        return redirect('high_availability:admin_nodes')
                    messages.error(request, compte_rendu['detail'])

    jeton, defaut_jeton = liaison.jeton_local(settings_obj)

    return render(request, 'high_availability/admin_liaison.html', {
        'form': form,
        'form_adresse': form_adresse,
        'settings_obj': settings_obj,
        'identite': identite.identite_locale(),
        'adresse_locale': liaison.adresse_locale(settings_obj),
        'jeton': jeton,
        'defaut_jeton': defaut_jeton,
        'compte_rendu': compte_rendu,
        'etat': liaison.etat_des_liaisons(),
    })


@super_admin_required
def ha_repartition_view(request):
    """Répartition de charge et serveurs de secours, sur un seul écran.

    LES DEUX ENSEMBLE, parce qu'ils se règlent ensemble. Un serveur qui
    encaisse la moitié du trafic et qu'on n'a pas autorisé à prendre la main
    laisse, à sa chute, la moitié des visiteurs sans destination. Séparer les
    deux écrans rendait cette contradiction invisible.

    Quatre actions : enregistrer, régler un serveur, publier le DNS, poser le
    bloc nginx. Les deux dernières touchent le trafic de production, et c'est
    pourquoi elles ne sont PAS faites à l'enregistrement : on règle, on relit
    ce que cela donnerait, puis on applique.
    """
    settings_obj = OrionHASettings.get_solo()
    action = request.POST.get('action', '') if request.method == 'POST' else ''

    form = OrionHARepartitionForm(instance=settings_obj)
    resultat = None

    if action == 'enregistrer':
        form = OrionHARepartitionForm(request.POST, instance=settings_obj)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.updated_by = request.user
            obj.save()
            messages.success(
                request,
                'Réglages de répartition enregistrés. Ils ne sont pas encore '
                'appliqués : utilisez « Publier le DNS » et « Poser le bloc '
                'nginx » ci-dessous.',
            )
            return redirect('high_availability:admin_repartition')

    elif action == 'serveur':
        node = get_object_or_404(OrionHANode, pk=request.POST.get('node_pk'))
        form_node = OrionHAPoidsForm(request.POST, instance=node)
        if form_node.is_valid():
            form_node.save()
            messages.success(request, f'Réglages de « {node.name} » enregistrés.')
        else:
            for champ, erreurs in form_node.errors.items():
                for erreur in erreurs:
                    messages.error(request, f'{node.name} — {erreur}')
        return redirect('high_availability:admin_repartition')

    elif action == 'dns':
        resultat = repartition.appliquer_dns(settings_obj)
        (messages.success if resultat['ok'] else messages.error)(
            request, resultat['detail'],
        )
        return redirect('high_availability:admin_repartition')

    elif action == 'nginx':
        ok, detail = repartition.appliquer_nginx(settings_obj)
        (messages.success if ok else messages.error)(request, detail)
        return redirect('high_availability:admin_repartition')

    tableau = repartition.membres_de_la_rotation(settings_obj)

    # Un formulaire par ligne : on règle serveur par serveur, en voyant la
    # part que chacun reçoit juste à côté.
    for ligne in tableau['lignes']:
        ligne['form'] = OrionHAPoidsForm(instance=ligne['node'])

    return render(request, 'high_availability/admin_repartition.html', {
        'form': form,
        'settings_obj': settings_obj,
        'tableau': tableau,
        'avertissements': repartition.avertissements(settings_obj),
        'plan_dns': repartition.plan_dns(settings_obj),
        'config_nginx': repartition.config_nginx(settings_obj),
        'precedence': repartition.serveurs_de_secours(settings_obj),
        'resultat': resultat,
    })


@super_admin_required
def ha_mesh_view(request):
    """Reseau prive entre serveurs, pilote depuis l'interface.

    Tout ceci n'existait qu'en ligne de commande, et les deux reglages
    (sous-reseau, port) n'etaient exposes nulle part : impossible de les
    changer autrement qu'en base.

    L'echange de cles reste manuel et le restera : aucune des deux cles
    n'existe avant que les deux machines soient installees, et aucune ne peut
    etre devinee par l'une pour l'autre. La page se contente de rendre cet
    echange lisible -- elle affiche la cle a copier, et accepte celle d'en
    face.
    """
    settings_obj = OrionHASettings.get_solo()
    action = request.POST.get('action', '') if request.method == 'POST' else ''

    form = OrionHAMeshForm(instance=settings_obj)
    form_pair = OrionHAPeerForm()

    if action == 'save':
        form = OrionHAMeshForm(request.POST, instance=settings_obj)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.updated_by = request.user
            obj.save()
            messages.success(request, 'Reglages du reseau prive enregistres.')
            return redirect('high_availability:admin_mesh')

    elif action == 'add-peer':
        # Le rang et la cle de CE serveur lui sont passes pour qu'il refuse les
        # deux saisies qui produisent une configuration que WireGuard rejette
        # -- avec, a la cle, une interface arretee et un message qui ne
        # designe pas la cause. La page affichant la cle locale juste au-dessus
        # du formulaire, la coller ici est l'erreur naturelle.
        local_courant = mesh_service.contexte_local(settings_obj)
        form_pair = OrionHAPeerForm(
            request.POST,
            rang_local=local_courant['config'].get('ORION_MESH_RANK'),
            cle_locale=local_courant['cle_publique'],
        )
        if form_pair.is_valid():
            ok, sortie = mesh_service.ajouter_pair(
                form_pair.cleaned_data['rang'],
                form_pair.cleaned_data['cle_publique'],
                form_pair.cleaned_data.get('endpoint') or '',
            )
            if ok:
                messages.success(request, sortie)
                return redirect('high_availability:admin_mesh')
            messages.error(request, sortie)

    elif action in ('init', 'hosts', 'up', 'media-key'):
        operations = {
            'init': mesh_service.initialiser,
            'hosts': mesh_service.poser_hosts,
            'up': mesh_service.activer,
            'media-key': mesh_service.cle_media,
        }
        ok, sortie = operations[action]()
        # La sortie est affichee telle quelle : « init » et « media-key »
        # contiennent la cle publique a copier, qui n'a d'interet que vue.
        if ok:
            messages.success(request, sortie)
        else:
            messages.error(request, sortie)
        return redirect('high_availability:admin_mesh')

    pairs = mesh_service.tableau_des_pairs(settings_obj)

    return render(request, 'high_availability/admin_mesh.html', {
        'form': form,
        'form_pair': form_pair,
        'settings_obj': settings_obj,
        'local': mesh_service.contexte_local(settings_obj),
        'etat': pairs['etat'],
        'lignes': pairs['lignes'],
    })

@super_admin_required
def ha_replication_view(request):
    return render(request, 'high_availability/admin_replication.html', {
        'statuses': OrionHAReplicationStatus.objects.select_related('node').all(),
    })


@super_admin_required
def ha_failover_view(request):
    return render(request, 'high_availability/admin_failover.html', {
        'active_node': get_active_node(),
        'best_target': select_best_failover_target(),
        'candidates': OrionHANode.objects.filter(
            role='secondary',
            is_enabled=True,
            is_failover_target=True,
        ).order_by('priority'),
    })


@super_admin_required
def ha_run_failover_view(request):
    if request.method != 'POST':
        return redirect('high_availability:admin_failover')

    node_id = request.POST.get('to_node')
    reason = request.POST.get('reason', 'Bascule manuelle depuis Super Admin')
    target_node = get_object_or_404(OrionHANode, node_id=node_id)

    try:
        event = run_manual_failover_to_node(
            target_node=target_node,
            started_by=request.user,
            reason=reason,
        )
        messages.success(
            request,
            f'Bascule terminée vers {target_node.name}. Événement #{event.id}.',
        )
    except Exception as exc:
        messages.error(request, f'Bascule échouée : {exc}')

    return redirect('high_availability:admin_failover')


@super_admin_required
def ha_events_view(request):
    return render(request, 'high_availability/admin_events.html', {
        'events': OrionHAFailoverEvent.objects.select_related(
            'from_node', 'to_node', 'started_by'
        ).all()[:100],
    })


@super_admin_required
def ha_check_nodes_view(request):
    results = check_all_ha_nodes()
    ok_count = sum(1 for r in results if r.get('ok'))
    messages.info(
        request,
        f'Vérification terminée : {ok_count} OK, {len(results) - ok_count} erreur(s).',
    )
    return redirect('high_availability:admin_nodes')
