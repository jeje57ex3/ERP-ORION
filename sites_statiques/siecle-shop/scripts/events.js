(() => {
  'use strict';
  const ROUTES = new Set(['events', 'event-calendar', 'grand-show', 'event-golden-card', 'event-golden-map', 'event-tickets', 'event-live', 'event-support']);
  let ticketQueueInterval = null;
  let ticketCountdownInterval = null;
  const esc = value => String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));

  function header(kicker, title, lead) {
    return `<header class="scl-event-page-head"><span class="scl-event-eyebrow">${kicker}</span><h1>${title}</h1><p>${lead}</p></header>`;
  }
  function presentation() {
    return `<div class="scl-event-area scl-event-presentation-page">
      <section class="scl-event-presentation-hero">
        <div class="scl-event-presentation-copy">
          <span class="scl-event-eyebrow">LA MAISON · PROGRAMMES & RENDEZ-VOUS</span>
          <h1>Les événements<br><em>SIÈCLE.</em></h1>
          <p>Un espace dédié aux projets qui font vivre la maison au-delà du vestiaire : création, communauté, talents et rencontres. Ici, tu peux comprendre chaque programme, retrouver les dates importantes et savoir comment y prendre part.</p>
          <div class="scl-presentation-actions">
            <a class="scl-event-button" href="#event-calendar">Consulter le calendrier <span>↗</span></a>
            <a class="scl-event-text-link" href="#grand-show">Découvrir le Grand Show ↗</a>
          </div>
          <div class="scl-calendar-hero-meta"><span>CRÉER</span><i></i><span>PARTICIPER</span><i></i><span>SE RENCONTRER</span></div>
        </div>
        <aside class="scl-presentation-hero-art" aria-label="Univers des événements SIÈCLE">
          <span class="scl-presentation-art-index">SCL · EVENTS / 2027</span>
          <div class="scl-presentation-art-beam"></div>
          <div class="scl-presentation-art-frame"><small>TIME LEAVES A MARK.</small><strong>BE PART<br>OF THE<br><em>STORY.</em></strong><span>FORME · MATIÈRE · MOUVEMENT</span></div>
          <span class="scl-presentation-art-foot">COMMUNITY · CREATORS · RUNWAY</span>
        </aside>
      </section>

      <section class="scl-presentation-purpose">
        <div class="scl-presentation-purpose-heading"><span class="scl-event-eyebrow">POURQUOI CET ESPACE ?</span><h2>Tout ce qui fait vivre<br><em>la communauté SIÈCLE.</em></h2></div>
        <div class="scl-presentation-purpose-copy"><p>La rubrique Événements rassemble les initiatives, les programmes créatifs et les rendez-vous de SIÈCLE. Elle sert de point d'entrée pour découvrir les projets, suivre leur déroulement, participer lorsqu'une inscription est ouverte et retrouver les informations pratiques au même endroit.</p><p>Les annonces importantes, les dates, les modalités de participation et les actualités du Grand Show seront centralisées ici. Les informations encore en préparation seront signalées comme telles.</p></div>
      </section>

      <section class="scl-presentation-pillars">
        <article><span>01 / DÉCOUVRIR</span><div class="scl-presentation-pillar-mark">01</div><h3>Comprendre les programmes.</h3><p>Chaque page présente un projet, son objectif, son fonctionnement et les prochaines étapes.</p></article>
        <article><span>02 / PARTICIPER</span><div class="scl-presentation-pillar-mark">02</div><h3>Prendre part à l'aventure.</h3><p>Quand les candidatures ou inscriptions sont ouvertes, tu retrouves ici les conditions et les accès utiles.</p></article>
        <article><span>03 / SUIVRE</span><div class="scl-presentation-pillar-mark">03</div><h3>Ne manquer aucun rendez-vous.</h3><p>Le calendrier regroupe les ouvertures, les clôtures et les grandes dates de l'année.</p></article>
      </section>

      <section class="scl-presentation-programs">
        <div class="scl-presentation-section-head"><div><span class="scl-event-eyebrow">LES UNIVERS & PROGRAMMES</span><h2>Plusieurs façons<br><em>de laisser sa marque.</em></h2></div><p>Les événements SIÈCLE ne se limitent pas à une seule soirée. Ils réunissent des projets créatifs, des talents et un rendez-vous annuel.</p></div>
        <div class="scl-presentation-program-list">
          <a href="#community-design" class="scl-presentation-program"><span class="scl-presentation-program-no">01</span><div><span class="scl-event-eyebrow">CRÉATION PARTICIPATIVE</span><h3>Community Design</h3><p>Trois sessions en 2027. Les gagnants réalisent un vêtement pour un Community Drop, puis développent chacun une collection complète présentée lors de la finale.</p></div><b>↗</b></a>
          <a href="#the-creators" class="scl-presentation-program"><span class="scl-presentation-program-no">02</span><div><span class="scl-event-eyebrow">GALERIE DES TALENTS</span><h3>The Creators</h3><p>Un espace éditorial pour découvrir les créateurs et les réalisations officiellement sélectionnés et publiés avec leur accord.</p></div><b>↗</b></a>
          <a href="#creator-awards" class="scl-presentation-program"><span class="scl-presentation-program-no">03</span><div><span class="scl-event-eyebrow">DISTINCTION ANNUELLE</span><h3>Creator Awards</h3><p>La cérémonie distingue le Creator of the Year. Le podium met à l'honneur les trois finalistes issus des sessions Community Design.</p></div><b>↗</b></a>
          <a href="#grand-show" class="scl-presentation-program scl-presentation-program-featured"><span class="scl-presentation-program-no">04</span><div><span class="scl-event-eyebrow">RENDEZ-VOUS ANNUEL · 18 DÉCEMBRE 2027</span><h3>SIÈCLE Grand Show</h3><p>La soirée de clôture : défilé SIÈCLE, présentation des collections complètes, cérémonie du podium et révélation du Creator of the Year.</p></div><b>↗</b></a>
        </div>
      </section>

      <section class="scl-presentation-access">
        <div><span class="scl-event-eyebrow">INFORMATIONS & ACCÈS</span><h2>Tout retrouver<br><em>au même endroit.</em></h2><p>Au fil de la préparation, cette rubrique donnera accès aux informations de la Golden Card, à la billetterie, aux conditions d'accès et à la diffusion en direct. Ces services ne seront activés qu'une fois leurs modalités confirmées.</p></div>
        <div class="scl-presentation-access-links"><a href="#event-calendar"><span><b>Calendrier 2027</b><small>Toutes les dates importantes</small></span><i>↗</i></a><a href="#event-golden-card"><span><b>Golden Card</b><small>Principe et modalités de l'opération</small></span><i>↗</i></a><a href="#event-golden-map"><span><b>Golden Map</b><small>Zones prévues pour les flyers</small></span><i>↗</i></a><a href="#event-tickets"><span><b>Billetterie</b><small>Tarifs envisagés · parcours test disponible</small></span><i>↗</i></a><a href="#event-live"><span><b>Live</b><small>Suivre le Grand Show à distance</small></span><i>↗</i></a><a href="#event-support"><span><b>Soutenir le Grand Show</b><small>Contribuer à la réalisation du projet</small></span><i>↗</i></a></div>
      </section>

      <section class="scl-presentation-final-cta"><span class="scl-event-eyebrow">ÉDITION 2027</span><h2>Une année à suivre.<br><em>Une histoire à vivre.</em></h2><p>Retrouve les dates des trois sessions Community Design et le rendez-vous annuel du 18 décembre 2027.</p><a class="scl-event-button" href="#event-calendar">Voir le calendrier 2027 <span>↗</span></a><small>Metz · lieu du Grand Show à confirmer · horaires en heure de Paris</small></section>
    </div>`;
  }

  const acceptedCalendarEvents = [{"start":"20270102","sortDate":"2027-01-02","month":1,"dateLabel":"02 JAN — 28 FÉV 2027","timeLabel":"","title":"Muse — premiers contacts et présentation du projet","category":"PARTENARIAT MUSE","description":"Présenter le concept SIÈCLE Grand Show, demander un premier échange et connaître les conditions générales.","href":"#grand-show"},{"start":"20270102","sortDate":"2027-01-02","month":1,"dateLabel":"02 JAN 2027","timeLabel":"","title":"Préparer les invitations artistes — Session 01","category":"INVITATIONS ARTISTES","description":"Préparer la liste de créateurs, designers, stylistes et artistes à contacter.","href":"#community-design"},{"start":"20270103","sortDate":"2027-01-03","month":1,"dateLabel":"03–07 JAN 2027","timeLabel":"","title":"Envoyer les invitations artistes — Session 01","category":"INVITATIONS ARTISTES","description":"Première campagne d’invitations pour présenter SIÈCLE Community Design. Une invitation ne garantit pas une sélection.","href":"#community-design"},{"start":"20270108T200000","sortDate":"2027-01-08","month":1,"dateLabel":"08 JAN 2027 · 20H00","timeLabel":"20h00","title":"Ouverture des candidatures — Community Design Session 01","category":"COMMUNITY DESIGN","description":"Ouverture proposée à 20h00, heure de Paris.","href":"#community-design"},{"start":"20270124T235900","sortDate":"2027-01-24","month":1,"dateLabel":"24 JAN 2027 · 23H59","timeLabel":"23h59","title":"Clôture des candidatures — Session 01 (23h59min59s)","category":"COMMUNITY DESIGN","description":"Échéance exacte prévue : 24 janvier à 23h59min59s, heure de Paris.","href":"#community-design"},{"start":"20270125","sortDate":"2027-01-25","month":1,"dateLabel":"25 JAN — 04 FÉV 2027","timeLabel":"","title":"Étude et sélection — Session 01","category":"COMMUNITY DESIGN","description":"Évaluation des candidatures et sélection du créateur gagnant.","href":"#community-design"},{"start":"20270205T200000","sortDate":"2027-02-05","month":2,"dateLabel":"05 FÉV 2027 · 20H00","timeLabel":"20h00","title":"Annonce du gagnant — Session 01","category":"COMMUNITY DESIGN","description":"Annonce proposée à 20h00, heure de Paris.","href":"#community-design"},{"start":"20270208","sortDate":"2027-02-08","month":2,"dateLabel":"08 FÉV — 07 MAR 2027","timeLabel":"","title":"Session 01 — direction créative et conception de la collection","category":"DROP 01","description":"Travail avec le créateur gagnant sur le concept, les silhouettes, les matières et la cohérence commerciale.","href":"#grand-show"},{"start":"20270301","sortDate":"2027-03-01","month":3,"dateLabel":"01–31 MAR 2027","timeLabel":"","title":"Muse — visite technique et première étude de capacité","category":"PARTENARIAT MUSE","description":"Visite du lieu envisagé, étude de l’espace, de la circulation, des accès et de la jauge potentielle.","href":"#grand-show"},{"start":"20270308","sortDate":"2027-03-08","month":3,"dateLabel":"08–28 MAR 2027","timeLabel":"","title":"Session 01 — faisabilité et prototypes","category":"DROP 01","description":"Vérifier la faisabilité, ajuster les modèles et valider les prototypes.","href":"#grand-show"},{"start":"20270329","sortDate":"2027-03-29","month":3,"dateLabel":"29 MAR — 25 AVR 2027","timeLabel":"","title":"Session 01 — production de la collection","category":"DROP 01","description":"Période prévisionnelle de production du Drop 01, à confirmer avec les fournisseurs.","href":"#grand-show"},{"start":"20270401","sortDate":"2027-04-01","month":4,"dateLabel":"01 AVR — 31 MAI 2027","timeLabel":"","title":"Muse — négociation du partenariat","category":"PARTENARIAT MUSE","description":"Négocier la mise à disposition de l’espace, les moyens techniques, les horaires, la sécurité, les coûts et un éventuel reversement sur la billetterie.","href":"#grand-show"},{"start":"20270406","sortDate":"2027-04-06","month":4,"dateLabel":"06–15 AVR 2027","timeLabel":"","title":"Envoyer les invitations artistes — Session 02","category":"INVITATIONS ARTISTES","description":"Deuxième campagne d’invitations au programme Community Design.","href":"#community-design"},{"start":"20270416T200000","sortDate":"2027-04-16","month":4,"dateLabel":"16 AVR 2027 · 20H00","timeLabel":"20h00","title":"Ouverture des candidatures — Community Design Session 02","category":"COMMUNITY DESIGN","description":"Ouverture proposée à 20h00, heure de Paris.","href":"#community-design"},{"start":"20270426","sortDate":"2027-04-26","month":4,"dateLabel":"26 AVR — 06 MAI 2027","timeLabel":"","title":"Drop 01 — photos et campagne de lancement","category":"DROP 01","description":"Préparer les visuels, les fiches produits et la communication de lancement.","href":"#grand-show"},{"start":"20270502T235900","sortDate":"2027-05-02","month":5,"dateLabel":"02 MAI 2027 · 23H59","timeLabel":"23h59","title":"Clôture des candidatures — Session 02 (23h59min59s)","category":"COMMUNITY DESIGN","description":"Échéance exacte prévue : 2 mai à 23h59min59s, heure de Paris.","href":"#community-design"},{"start":"20270503","sortDate":"2027-05-03","month":5,"dateLabel":"03–13 MAI 2027","timeLabel":"","title":"Étude et sélection — Session 02","category":"COMMUNITY DESIGN","description":"Évaluation des candidatures et sélection du créateur gagnant.","href":"#community-design"},{"start":"20270507T200000","sortDate":"2027-05-07","month":5,"dateLabel":"07 MAI 2027 · 20H00","timeLabel":"20h00","title":"Lancement commercial — DROP 01","category":"DROP 01","description":"Lancement proposé à 20h00, heure de Paris.","href":"#grand-show"},{"start":"20270514T200000","sortDate":"2027-05-14","month":5,"dateLabel":"14 MAI 2027 · 20H00","timeLabel":"20h00","title":"Annonce du gagnant — Session 02","category":"COMMUNITY DESIGN","description":"Annonce proposée à 20h00, heure de Paris.","href":"#community-design"},{"start":"20270517","sortDate":"2027-05-17","month":5,"dateLabel":"17 MAI — 13 JUI 2027","timeLabel":"","title":"Session 02 — direction créative et conception de la collection","category":"DROP 02","description":"Travail avec le créateur gagnant sur le concept, les silhouettes et les choix de fabrication.","href":"#grand-show"},{"start":"20270601","sortDate":"2027-06-01","month":6,"dateLabel":"01–30 JUI 2027","timeLabel":"","title":"Muse — validation écrite des conditions","category":"PARTENARIAT MUSE","description":"Objectif : obtenir une confirmation écrite du lieu, de la jauge autorisée, des conditions d’accès, des coûts et des responsabilités.","href":"#grand-show"},{"start":"20270614","sortDate":"2027-06-14","month":6,"dateLabel":"14 JUI — 04 JUIL 2027","timeLabel":"","title":"Session 02 — faisabilité et prototypes","category":"DROP 02","description":"Validation de la faisabilité, ajustements et validation des prototypes.","href":"#grand-show"},{"start":"20270629","sortDate":"2027-06-29","month":6,"dateLabel":"29 JUI — 08 JUIL 2027","timeLabel":"","title":"Envoyer les invitations artistes — Session 03","category":"INVITATIONS ARTISTES","description":"Troisième campagne d’invitations au programme Community Design.","href":"#community-design"},{"start":"20270701","sortDate":"2027-07-01","month":7,"dateLabel":"01 JUIL — 31 AOÛ 2027","timeLabel":"","title":"Grand Show — prestataires, sponsors, équipe et budget","category":"PRODUCTION GRAND SHOW","description":"Identifier les prestataires et partenaires, établir les devis, construire l’équipe et consolider le budget.","href":"#grand-show"},{"start":"20270705","sortDate":"2027-07-05","month":7,"dateLabel":"05 JUIL — 01 AOÛ 2027","timeLabel":"","title":"Session 02 — production de la collection","category":"DROP 02","description":"Période prévisionnelle de production du Drop 02, à confirmer avec les fournisseurs.","href":"#grand-show"},{"start":"20270709T200000","sortDate":"2027-07-09","month":7,"dateLabel":"09 JUIL 2027 · 20H00","timeLabel":"20h00","title":"Ouverture des candidatures — Community Design Session 03","category":"COMMUNITY DESIGN","description":"Ouverture proposée à 20h00, heure de Paris.","href":"#community-design"},{"start":"20270716","sortDate":"2027-07-16","month":7,"dateLabel":"16 JUIL — 15 AOÛ 2027","timeLabel":"","title":"Golden Card — génération et sécurisation des 10 000 codes","category":"GOLDEN CARD","description":"Préparer les codes uniques, les règles d’enregistrement, les contrôles anti-doublons et les tests. Mécanique à valider avant impression.","href":"#event-golden-card"},{"start":"20270725T235900","sortDate":"2027-07-25","month":7,"dateLabel":"25 JUIL 2027 · 23H59","timeLabel":"23h59","title":"Clôture des candidatures — Session 03 (23h59min59s)","category":"COMMUNITY DESIGN","description":"Échéance exacte prévue : 25 juillet à 23h59min59s, heure de Paris.","href":"#community-design"},{"start":"20270726","sortDate":"2027-07-26","month":7,"dateLabel":"26 JUIL — 05 AOÛ 2027","timeLabel":"","title":"Étude et sélection — Session 03","category":"COMMUNITY DESIGN","description":"Évaluation des candidatures et sélection du créateur gagnant.","href":"#community-design"},{"start":"20270802","sortDate":"2027-08-02","month":8,"dateLabel":"02–12 AOÛ 2027","timeLabel":"","title":"Drop 02 — photos et campagne de lancement","category":"DROP 02","description":"Préparer les visuels, les fiches produits et la communication de lancement.","href":"#grand-show"},{"start":"20270806T200000","sortDate":"2027-08-06","month":8,"dateLabel":"06 AOÛ 2027 · 20H00","timeLabel":"20h00","title":"Annonce du gagnant — Session 03","category":"COMMUNITY DESIGN","description":"Annonce proposée à 20h00, heure de Paris.","href":"#community-design"},{"start":"20270809","sortDate":"2027-08-09","month":8,"dateLabel":"09 AOÛ — 05 SEP 2027","timeLabel":"","title":"Session 03 — direction créative et conception de la collection","category":"DROP 03","description":"Travail avec le créateur gagnant sur la collection destinée à être présentée au Grand Show.","href":"#grand-show"},{"start":"20270813T200000","sortDate":"2027-08-13","month":8,"dateLabel":"13 AOÛ 2027 · 20H00","timeLabel":"20h00","title":"Lancement commercial — DROP 02","category":"DROP 02","description":"Lancement proposé à 20h00, heure de Paris.","href":"#grand-show"},{"start":"20270816","sortDate":"2027-08-16","month":8,"dateLabel":"16–31 AOÛ 2027","timeLabel":"","title":"Golden Card — impression des 10 000 cartes","category":"GOLDEN CARD","description":"Impression des cartes avec visuel identique et codes uniques. Vérifier les épreuves et la qualité des données variables.","href":"#event-golden-card"},{"start":"20270901","sortDate":"2027-09-01","month":9,"dateLabel":"01 SEP — 15 NOV 2027","timeLabel":"","title":"Golden Card — distribution des cartes","category":"GOLDEN CARD","description":"Début de distribution le 1er septembre et fin prévue le 15 novembre. Lieux et volumes de distribution à confirmer.","href":"#event-golden-card"},{"start":"20270901","sortDate":"2027-09-01","month":9,"dateLabel":"01 SEP — 15 NOV 2027","timeLabel":"","title":"Golden Card — période d’enregistrement des codes","category":"GOLDEN CARD","description":"Période proposée d’enregistrement des codes sur le site. Les modalités définitives et les conditions du jeu doivent être validées avant ouverture.","href":"#event-golden-card"},{"start":"20270901","sortDate":"2027-09-01","month":9,"dateLabel":"01–30 SEP 2027","timeLabel":"","title":"Grand Show — premiers contacts avec personnalités et jury potentiel","category":"INVITATIONS GRAND SHOW","description":"Prise de contact avec personnalités du secteur et profils envisagés pour le jury. Participation non confirmée.","href":"#grand-show"},{"start":"20270901","sortDate":"2027-09-01","month":9,"dateLabel":"01–30 SEP 2027","timeLabel":"","title":"Grand Show — préparation technique et communication","category":"PRODUCTION GRAND SHOW","description":"Préparer le plan technique, la communication officielle et l’organisation opérationnelle.","href":"#grand-show"},{"start":"20270906","sortDate":"2027-09-06","month":9,"dateLabel":"06 SEP — 03 OCT 2027","timeLabel":"","title":"Session 03 — faisabilité et prototypes","category":"DROP 03","description":"Vérifier la faisabilité, réaliser les ajustements et valider les prototypes.","href":"#grand-show"},{"start":"20271001","sortDate":"2027-10-01","month":10,"dateLabel":"01 OCT — 17 DÉC 2027","timeLabel":"","title":"Billetterie — tarif étudiant à 5 €","category":"BILLETTERIE","description":"Tarif étudiant envisagé à 5 € sur présentation d’un justificatif valide, dans la limite des places disponibles. Activation sous réserve de validation du lieu et de la jauge.","href":"#event-tickets"},{"start":"20271001","sortDate":"2027-10-01","month":10,"dateLabel":"01–31 OCT 2027","timeLabel":"","title":"Grand Show — campagne de communication et programme","category":"PRODUCTION GRAND SHOW","description":"Déployer la communication et avancer le programme détaillé sous réserve des validations nécessaires.","href":"#grand-show"},{"start":"20271001","sortDate":"2027-10-01","month":10,"dateLabel":"01–31 OCT 2027","timeLabel":"","title":"Grand Show — invitations artistes, créateurs et partenaires","category":"INVITATIONS GRAND SHOW","description":"Envoi des invitations à assister à l’événement aux artistes, créateurs et partenaires. À distinguer des invitations à candidater au Community Design.","href":"#grand-show"},{"start":"20271001T200000","sortDate":"2027-10-01","month":10,"dateLabel":"01 OCT 2027 · 20H00","timeLabel":"20h00","title":"Ouverture de la billetterie — prévente à 8 €","category":"BILLETTERIE","description":"Ouverture proposée à 20h00, heure de Paris. Tarif prévente envisagé à 8 €. Billetterie à activer après validation écrite du lieu, de la jauge et des conditions.","href":"#event-tickets"},{"start":"20271004","sortDate":"2027-10-04","month":10,"dateLabel":"04 OCT — 21 NOV 2027","timeLabel":"","title":"Session 03 — production de la collection","category":"DROP 03","description":"Période prévisionnelle de production. Les pièces doivent être prêtes pour le Grand Show du 18 décembre. Délais à confirmer avec les fournisseurs.","href":"#grand-show"},{"start":"20271031T235900","sortDate":"2027-10-31","month":10,"dateLabel":"31 OCT 2027 · 23H59","timeLabel":"23h59","title":"Fin de la prévente à 8 € (23h59min59s)","category":"BILLETTERIE","description":"Fin prévue de la prévente à 8 € le 31 octobre à 23h59min59s, heure de Paris.","href":"#event-tickets"},{"start":"20271101","sortDate":"2027-11-01","month":11,"dateLabel":"01–30 NOV 2027","timeLabel":"","title":"Grand Show — finalisation du programme et de la production","category":"PRODUCTION GRAND SHOW","description":"Confirmer les intervenants, les équipes, les prestataires, les besoins techniques et les déroulés.","href":"#grand-show"},{"start":"20271101","sortDate":"2027-11-01","month":11,"dateLabel":"01–30 NOV 2027","timeLabel":"","title":"Grand Show — invitations presse et professionnels","category":"INVITATIONS GRAND SHOW","description":"Envoi des invitations à la presse, aux professionnels de la mode et aux invités spéciaux.","href":"#grand-show"},{"start":"20271101T000000","sortDate":"2027-11-01","month":11,"dateLabel":"01 NOV 2027 · 00H00","timeLabel":"00h00","title":"Passage au tarif normal — 10 €","category":"BILLETTERIE","description":"Tarif normal envisagé à 10 € à partir du 1er novembre. Sous réserve de validation des conditions de billetterie.","href":"#event-tickets"},{"start":"20271116","sortDate":"2027-11-16","month":11,"dateLabel":"16–19 NOV 2027","timeLabel":"","title":"Golden Card — vérification des participations et invitations","category":"GOLDEN CARD","description":"Vérifier les participations éligibles et préparer les invitations gratuites selon le règlement définitif. Objectif envisagé : 250 invitations.","href":"#event-golden-card"},{"start":"20271122","sortDate":"2027-11-22","month":11,"dateLabel":"22 NOV — 12 DÉC 2027","timeLabel":"","title":"Drop 03 — photos, communication et préparation commerciale","category":"DROP 03","description":"Préparer les visuels et la campagne. La collection est présentée lors du Grand Show avant l’ouverture commerciale prévue le 19 décembre.","href":"#grand-show"},{"start":"20271122","sortDate":"2027-11-22","month":11,"dateLabel":"22 NOV 2027","timeLabel":"","title":"Présentation des trois collections et des trois finalistes","category":"CREATOR AWARDS","description":"Présentation officielle des trois collections Community Design et annonce des trois finalistes au Creator of the Year.","href":"#creator-awards"},{"start":"20271201","sortDate":"2027-12-01","month":12,"dateLabel":"01–10 DÉC 2027","timeLabel":"","title":"Grand Show — confirmation des présences","category":"INVITATIONS GRAND SHOW","description":"Collecter les réponses et confirmer les présences des invités.","href":"#grand-show"},{"start":"20271201T200000","sortDate":"2027-12-01","month":12,"dateLabel":"01 DÉC 2027 · 20H00","timeLabel":"20h00","title":"Ouverture des votes — Creator of the Year","category":"CREATOR AWARDS","description":"Ouverture proposée à 20h00. Formule prévue : 60 % vote communautaire et 40 % jury SIÈCLE. Aucun score intermédiaire public.","href":"#creator-awards"},{"start":"20271211","sortDate":"2027-12-11","month":12,"dateLabel":"11–17 DÉC 2027","timeLabel":"","title":"Grand Show — rappels et vérifications des invités","category":"INVITATIONS GRAND SHOW","description":"Envoyer les rappels et vérifier les listes d’invités et les conditions d’accès.","href":"#grand-show"},{"start":"20271212T235900","sortDate":"2027-12-12","month":12,"dateLabel":"12 DÉC 2027 · 23H59","timeLabel":"23h59","title":"Clôture des votes — Creator of the Year (23h59min59s)","category":"CREATOR AWARDS","description":"Fin prévue des votes à 23h59min59s, heure de Paris.","href":"#creator-awards"},{"start":"20271213","sortDate":"2027-12-13","month":12,"dateLabel":"13–16 DÉC 2027","timeLabel":"","title":"Creator Awards — vérification et validation des résultats","category":"CREATOR AWARDS","description":"Vérification des votes, contrôles et validation du résultat final. Les scores restent confidentiels.","href":"#creator-awards"},{"start":"20271213","sortDate":"2027-12-13","month":12,"dateLabel":"13–15 DÉC 2027","timeLabel":"","title":"Grand Show — coordination finale","category":"PRODUCTION GRAND SHOW","description":"Coordination avec les équipes, prestataires, artistes, mannequins et organisateurs.","href":"#grand-show"},{"start":"20271216","sortDate":"2027-12-16","month":12,"dateLabel":"16 DÉC 2027","timeLabel":"","title":"Grand Show — installation technique","category":"PRODUCTION GRAND SHOW","description":"Installation sous réserve de l’autorisation du lieu et du calendrier d’accès fixé par Muse ou le lieu retenu.","href":"#grand-show"},{"start":"20271217","sortDate":"2027-12-17","month":12,"dateLabel":"17 DÉC 2027","timeLabel":"","title":"Creator Awards — verrouillage du résultat et préparation du reveal","category":"CREATOR AWARDS","description":"Résultat définitif sécurisé et préparation de la séquence de révélation en sept étapes.","href":"#creator-awards"},{"start":"20271217","sortDate":"2027-12-17","month":12,"dateLabel":"17 DÉC 2027","timeLabel":"","title":"Grand Show — répétitions et tests","category":"PRODUCTION GRAND SHOW","description":"Répétitions, tests son et lumière, tests du livestream, vérification des parcours et briefing des équipes.","href":"#grand-show"},{"start":"20271217T180000","sortDate":"2027-12-17","month":12,"dateLabel":"17 DÉC 2027 · 18H00","timeLabel":"18h00","title":"Clôture prévisionnelle de la billetterie","category":"BILLETTERIE","description":"Clôture proposée à 18h00, sauf fermeture anticipée si la jauge autorisée est atteinte.","href":"#event-tickets"},{"start":"20271218T200000","sortDate":"2027-12-18","month":12,"dateLabel":"18 DÉC 2027 · 20H00","timeLabel":"20h00","title":"SIÈCLE GRAND SHOW 2027","category":"GRAND SHOW","description":"Événement prévu à 20h00 à Metz. Lieu, capacité, horaires d’accès et autorisations restent à confirmer. Programme : défilé SIÈCLE, trois collections Community Design, podium et reveal Creator of the Year.","href":"#grand-show"},{"start":"20271219T100000","sortDate":"2027-12-19","month":12,"dateLabel":"19 DÉC 2027 · 10H00","timeLabel":"10h00","title":"Lancement commercial — DROP 03","category":"DROP 03","description":"Lancement proposé à 10h00, heure de Paris, au lendemain du Grand Show.","href":"#grand-show"}];

  function renderAcceptedCalendarTimeline() {
    const grouped = new Map();
    acceptedCalendarEvents.forEach(item => {
      if (!grouped.has(item.month)) grouped.set(item.month, []);
      grouped.get(item.month).push(item);
    });
    return [...grouped.entries()].map(([month, items]) => `
      <section class="scl-calendar-month-group" aria-label="${month_long[month - 1]} 2027">
        <h3 class="scl-calendar-month-title">${month_long[month - 1]} <span>2027</span></h3>
        ${items.map(item => `
          <article class="scl-calendar-event-row">
            <time datetime="${item.start.length===8 ? `${item.start.slice(0,4)}-${item.start.slice(4,6)}-${item.start.slice(6,8)}` : `${item.start.slice(0,4)}-${item.start.slice(4,6)}-${item.start.slice(6,8)}T${item.start.slice(9,11)}:${item.start.slice(11,13)}`}"><b>${item.dateLabel.split(' ')[0]}</b><span>${item.dateLabel}</span></time>
            <div class="scl-calendar-event-copy"><span class="scl-calendar-type">${item.category}</span><h4>${esc(item.title)}</h4><p>${esc(item.description)}</p></div>
            <a href="${item.href}" aria-label="En savoir plus : ${esc(item.title)}">↗</a>
          </article>`).join('')}
      </section>`).join('');
  }

  const month_long = ['JANVIER','FÉVRIER','MARS','AVRIL','MAI','JUIN','JUILLET','AOÛT','SEPTEMBRE','OCTOBRE','NOVEMBRE','DÉCEMBRE'];

  function calendar() {
    return `<div class="scl-event-area scl-calendar-page">
      <section class="scl-calendar-hero">
        <div class="scl-calendar-hero-copy">
          <span class="scl-event-eyebrow">SIÈCLE · CALENDRIER ANNUEL</span>
          <h1>Le calendrier<br><em>2027.</em></h1>
          <p>Le planning complet accepté pour 2027 : candidatures, création des collections, Drops, Golden Card, invitations, billetterie et Grand Show. Les périodes sont présentées dans l’ordre chronologique.</p>
          <div class="scl-calendar-hero-meta"><span>3 SESSIONS</span><i></i><span>3 DROPS</span><i></i><span>63 ÉCHÉANCES</span><i></i><span>HEURE DE PARIS</span></div>
          <a class="scl-event-button" href="#grand-show">Découvrir le Grand Show <span>↗</span></a>
        </div>
        <aside class="scl-calendar-feature-date">
          <span class="scl-event-eyebrow">À RETENIR</span>
          <div class="scl-calendar-feature-day">18</div>
          <div class="scl-calendar-feature-month">DÉCEMBRE 2027</div>
          <div class="scl-calendar-feature-rule"></div>
          <strong>LE SIÈCLE GRAND SHOW</strong>
          <span>SAMEDI · 20H00</span>
          <small>Metz · lieu à confirmer</small>
        </aside>
      </section>

      <section class="scl-calendar-overview-head">
        <div><span class="scl-event-eyebrow">LES TROIS SESSIONS COMMUNITY DESIGN</span><h2>Trois sessions.<br><em>Trois collections.</em></h2></div>
        <p>Les périodes de candidatures et toutes les étapes de sélection et de production figurent dans le fil chronologique ci-dessous. Toutes les heures sont exprimées en heure de Paris.</p>
      </section>

      <section class="scl-calendar-cards" aria-label="Les dates principales de 2027">
        <article class="scl-calendar-card">
          <div class="scl-calendar-card-top"><span>01 / COMMUNITY DESIGN</span><span>SESSION 01</span></div>
          <div class="scl-calendar-card-date"><strong>08—24</strong><span>JANVIER</span></div>
          <h3>Première session.</h3>
          <p>Candidatures du 8 janvier à 20h00 au 24 janvier à 23h59min59s. Annonce du gagnant le 5 février à 20h00.</p>
          <a href="#community-design">Voir Community Design ↗</a>
        </article>
        <article class="scl-calendar-card">
          <div class="scl-calendar-card-top"><span>02 / COMMUNITY DESIGN</span><span>SESSION 02</span></div>
          <div class="scl-calendar-card-date"><strong>16—02</strong><span>AVRIL — MAI</span></div>
          <h3>Deuxième session.</h3>
          <p>Candidatures du 16 avril à 20h00 au 2 mai à 23h59min59s. Annonce du gagnant le 14 mai à 20h00.</p>
          <a href="#community-design">Voir Community Design ↗</a>
        </article>
        <article class="scl-calendar-card">
          <div class="scl-calendar-card-top"><span>03 / COMMUNITY DESIGN</span><span>SESSION 03</span></div>
          <div class="scl-calendar-card-date"><strong>09—25</strong><span>JUILLET</span></div>
          <h3>Troisième session.</h3>
          <p>Candidatures du 9 juillet à 20h00 au 25 juillet à 23h59min59s. Annonce du gagnant le 6 août à 20h00.</p>
          <a href="#community-design">Voir Community Design ↗</a>
        </article>
        <article class="scl-calendar-card scl-calendar-card-final">
          <div class="scl-calendar-card-top"><span>04 / RENDEZ-VOUS ANNUEL</span><span>GRANDE FINALE</span></div>
          <div class="scl-calendar-card-date"><strong>18</strong><span>DÉCEMBRE</span></div>
          <h3>SIÈCLE Grand Show.</h3>
          <p>Présentation des trois collections complètes, cérémonie du podium, révélation du Creator of the Year et tirage Golden Card prévu pendant la soirée.</p>
          <a href="#grand-show">Découvrir la soirée ↗</a>
        </article>
      </section>

      <section class="scl-calendar-timeline-section">
        <div class="scl-calendar-section-heading"><span class="scl-event-eyebrow">LE PLANNING ACCEPTÉ · 63 ÉCHÉANCES</span><h2>Le fil de l'année.</h2></div>
        <div class="scl-calendar-timeline scl-calendar-full-timeline">${renderAcceptedCalendarTimeline()}</div>
      </section>

      <section class="scl-calendar-more">
        <div><span class="scl-event-eyebrow">POUR EN SAVOIR PLUS</span><h2>Les programmes<br><em>SIÈCLE.</em></h2></div>
        <div class="scl-calendar-more-links">
          <a href="#community-design">Community Design <span>↗</span></a>
          <a href="#the-creators">The Creators <span>↗</span></a>
          <a href="#creator-awards">Creator Awards <span>↗</span></a>
          <a href="#event-golden-card">Golden Card <span>↗</span></a>
          <a href="#event-golden-map">Golden Map <span>↗</span></a>
          <a href="#event-tickets">Billetterie <span>↗</span></a>
          <a href="#event-live">Live <span>↗</span></a>
        </div>
      </section>
      <section class="scl-calendar-note"><span class="scl-event-eyebrow">PLANNING PRÉVISIONNEL</span><p>Ce calendrier reprend les 63 échéances du fichier Apple Calendar accepté. Les dates restent un planning de travail : les validations de Muse, du lieu, de la jauge, des fournisseurs, des partenaires et des conditions de billetterie restent nécessaires avant toute annonce ou activation définitive.</p></section>
    </div>`;
  }
  function grandShow() {
    return `<div class="scl-event-area scl-grand-show-page">
      <section class="scl-grand-show-hero"><div class="scl-grand-show-copy"><span class="scl-event-eyebrow">LE RENDEZ-VOUS PRINCIPAL · ÉDITION 2027</span><h1>SIÈCLE<br><em>Grand Show.</em></h1><p>Une nuit pour célébrer la mode, la créativité et les talents qui laissent leur empreinte.</p><div class="scl-grand-show-date"><b>18</b><span><strong>DÉCEMBRE 2027</strong><small>SAMEDI · 20H00 · HEURE DE PARIS</small></span></div><div class="scl-event-facts"><span><b>METZ</b><small>Lieu à confirmer</small></span><span><b>1 000</b><small>Personnes visées · objectif non garanti</small></span></div></div><div class="scl-grand-show-art"><div class="scl-grand-beam"></div><div class="scl-grand-runway"><span>SIÈCLE</span><b>THE<br>GRAND<br>SHOW</b><small>TIME LEAVES A MARK.</small></div></div></section>
      <section class="scl-event-program-block"><div class="scl-event-section-head"><div><span class="scl-event-eyebrow">LE DÉROULÉ ENVISAGÉ</span><h2>Une soirée en<br><em>plusieurs temps.</em></h2></div><p>Un programme de travail qui sera ajusté avec le lieu, la production et les équipes.</p></div><div class="scl-show-timeline">
        <article><span>01</span><div><h3>Ouverture cinématique</h3><p>Lancement de la soirée et introduction de l’univers SIÈCLE.</p></div></article>
        <article><span>02</span><div><h3>Défilé SIÈCLE</h3><p>Présentation des silhouettes et des ensembles de la maison.</p></div></article>
        <article><span>03</span><div><h3>Community Design</h3><p>Présentation des trois collections créées avec les gagnants des sessions 2027.</p></div></article>
        <article><span>04</span><div><h3>Creator Awards</h3><p>Présentation des finalistes et cérémonie de clôture.</p></div></article>
        <article><span>05</span><div><h3>Podium &amp; révélation</h3><p>Annonce du podium puis révélation du Creator of the Year et remise du trophée.</p></div></article>
      </div></section>
      <section class="scl-event-three-points"><article><span>01 / COLLECTIONS</span><h3>La vision SIÈCLE.</h3><p>Un défilé imaginé autour du streetwear avant-gardiste et de l’élégance contemporaine.</p></article><article><span>02 / CRÉATEURS</span><h3>Trois collections.</h3><p>Les créations issues des trois sessions Community Design 2027.</p></article><article><span>03 / DISTINCTION</span><h3>Un titre majeur.</h3><p>Creator of the Year, distinction principale de la première édition des Creator Awards.</p></article></section>
      <section class="scl-event-partner-note"><div><span class="scl-event-eyebrow">LE LIEU</span><h2>Metz, en préparation.</h2><p>Muse est envisagé comme lieu partenaire. Aucune collaboration ni capacité d’accueil n’est confirmée à ce stade. Le lieu définitif sera communiqué après accord.</p></div><div class="scl-event-status">PARTENARIAT EN DISCUSSION</div></section>
      <div class="scl-event-next-links"><a href="#community-design">Découvrir Community Design ↗</a><a href="#creator-awards">Découvrir Creator Awards ↗</a><a href="#event-tickets">Informations billetterie ↗</a><a href="#event-support">Soutenir le projet ↗</a></div>
    </div>`;
  }
  function goldenCard() {
    return `<div class="scl-event-area scl-event-info-page">${header('OPÉRATION PARTICIPATIVE · EN PRÉPARATION', 'Golden<br><em>Card.</em>', 'Une opération autour de 10 000 cartes, avec un code unique et un accès aux informations du Grand Show.')}
      <section class="scl-golden-layout"><div class="scl-golden-card-visual"><div class="scl-golden-card"><div><small>SIÈCLE · 2027</small><span>GOLDEN</span><b>CARD</b></div><footer><i>10 000 CARTES ENVISAGÉES</i><strong>SCL</strong></footer></div></div><div class="scl-golden-copy"><span class="scl-event-eyebrow">LE PRINCIPE ENVISAGÉ</span><h2>Une carte.<br><em>Un code unique.</em></h2><p>Chaque carte serait visuellement identique et porterait un code individuel ainsi qu’un QR code commun permettant d’accéder à la page d’enregistrement.</p><ul><li>10 000 cartes prévues dans le concept.</li><li>250 invitations gratuites envisagées pour le Grand Show.</li><li>Les autres personnes pourraient acheter un billet, selon les places disponibles.</li><li>Les modalités du tirage, les dates et le règlement restent à finaliser.</li></ul><p class="scl-event-disclaimer">Aucune carte n’est actuellement activable. Le dispositif technique et le règlement devront être finalisés avant distribution.</p></div></section>
      <section class="scl-event-next-links"><a href="#event-golden-map">Explorer la Golden Map ↗</a><a href="#event-tickets">Voir les tarifs envisagés ↗</a><a href="#grand-show">Retour au Grand Show ↗</a></section></div>`;
  }
  const goldenMapZones = [
    { id:'messin', name:'Bassin messin', department:'moselle', flyers:3200, cities:'Metz · Montigny-lès-Metz · Woippy · Marly' },
    { id:'north', name:'Nord Moselle', department:'moselle', flyers:1500, cities:'Thionville · Yutz · Hayange · Fameck' },
    { id:'centre', name:'Centre Moselle', department:'moselle', flyers:1400, cities:'Saint-Avold · Faulquemont · Freyming-Merlebach · Creutzwald' },
    { id:'east', name:'Est Moselle', department:'moselle', flyers:1000, cities:'Forbach · Stiring-Wendel' },
    { id:'southeast', name:'Sud-est Moselle', department:'moselle', flyers:700, cities:'Sarreguemines' },
    { id:'nancy', name:'Nancy', department:'meurthe', flyers:1000, cities:'Nancy et secteur proche' },
    { id:'pam', name:'Pont-à-Mousson', department:'meurthe', flyers:500, cities:'Pont-à-Mousson et secteur proche' },
    { id:'amneville', name:'Amnéville · Hagondange · Rombas', department:'moselle', flyers:400, cities:'Amnéville · Hagondange · Rombas' },
    { id:'sarrebourg', name:'Sarrebourg', department:'moselle', flyers:300, cities:'Sarrebourg et secteur proche' }
  ];
  // Approximate municipal-centre coordinates for the city selector; shop pins use each confirmed store's exact coordinates.
  const goldenMapCities = [
    { id:'metz', name:'Metz', zoneId:'messin', department:'moselle', lat:49.1193, lng:6.1757 },
    { id:'montigny-les-metz', name:'Montigny-lès-Metz', zoneId:'messin', department:'moselle', lat:49.0993, lng:6.1532 },
    { id:'woippy', name:'Woippy', zoneId:'messin', department:'moselle', lat:49.1519, lng:6.1522 },
    { id:'marly', name:'Marly', zoneId:'messin', department:'moselle', lat:49.0624, lng:6.1548 },
    { id:'thionville', name:'Thionville', zoneId:'north', department:'moselle', lat:49.3580, lng:6.1680 },
    { id:'yutz', name:'Yutz', zoneId:'north', department:'moselle', lat:49.3550, lng:6.1920 },
    { id:'hayange', name:'Hayange', zoneId:'north', department:'moselle', lat:49.3270, lng:6.0620 },
    { id:'fameck', name:'Fameck', zoneId:'north', department:'moselle', lat:49.2980, lng:6.1110 },
    { id:'saint-avold', name:'Saint-Avold', zoneId:'centre', department:'moselle', lat:49.1040, lng:6.7040 },
    { id:'faulquemont', name:'Faulquemont', zoneId:'centre', department:'moselle', lat:49.0470, lng:6.5980 },
    { id:'freyming-merlebach', name:'Freyming-Merlebach', zoneId:'centre', department:'moselle', lat:49.1490, lng:6.7770 },
    { id:'creutzwald', name:'Creutzwald', zoneId:'centre', department:'moselle', lat:49.2060, lng:6.6960 },
    { id:'forbach', name:'Forbach', zoneId:'east', department:'moselle', lat:49.1880, lng:6.9000 },
    { id:'stiring-wendel', name:'Stiring-Wendel', zoneId:'east', department:'moselle', lat:49.2010, lng:6.9290 },
    { id:'sarreguemines', name:'Sarreguemines', zoneId:'southeast', department:'moselle', lat:49.1090, lng:7.0670 },
    { id:'nancy', name:'Nancy', zoneId:'nancy', department:'meurthe', lat:48.6920, lng:6.1840 },
    { id:'pont-a-mousson', name:'Pont-à-Mousson', zoneId:'pam', department:'meurthe', lat:48.9040, lng:6.0540 },
    { id:'amneville', name:'Amnéville', zoneId:'amneville', department:'moselle', lat:49.2560, lng:6.1430 },
    { id:'hagondange', name:'Hagondange', zoneId:'amneville', department:'moselle', lat:49.2530, lng:6.1650 },
    { id:'rombas', name:'Rombas', zoneId:'amneville', department:'moselle', lat:49.2490, lng:6.0940 },
    { id:'sarrebourg', name:'Sarrebourg', zoneId:'sarrebourg', department:'moselle', lat:48.7350, lng:7.0570 }
  ];
  const goldenMapFmt = value => Number(value || 0).toLocaleString('fr-FR');
  const goldenMapZoneById = Object.fromEntries(goldenMapZones.map(zone => [zone.id, zone]));

  function goldenMap() {
    const cityButtons = goldenMapCities.map(city => {
      const zone = goldenMapZoneById[city.zoneId];
      return `<button type="button" class="scl-golden-city-card${city.id === 'metz' ? ' is-selected' : ''}" data-map-city-card="${city.id}">
        <span>${city.department === 'moselle' ? 'MOSELLE' : 'MEURTHE-ET-MOSELLE'} · ${esc(zone.name)}</span><strong>${esc(city.name)}</strong><small>Voir les points de dépôt ↗</small>
      </button>`;
    }).join('');
    return `<div class="scl-event-area scl-event-info-page scl-golden-map-page">
      ${header('DISTRIBUTION RÉGIONALE · PRÉPARATION 2027', 'Golden<br><em>Map.</em>', 'Explore les villes de la campagne SIÈCLE. Sélectionne une ville pour afficher les commerces qui ont réellement reçu des flyers ou des Golden Cards, avec leurs photos et leurs points de dépôt.')}
      <section class="scl-golden-map-intro">
        <div><span class="scl-event-eyebrow">UNE DIFFUSION SUR LE TERRITOIRE</span><h2>Chaque dépôt.<br><em>Un point sur la carte.</em></h2><p>La répartition cible reste de 10 000 flyers sur neuf zones. Les repères de villes servent à explorer le territoire ; les commerces ne seront affichés qu'après distribution réelle et autorisation de publication.</p></div>
        <div class="scl-golden-map-kpis"><div><strong>10 000</strong><span>FLYERS · OBJECTIF ENVISAGÉ</span></div><div><strong>21</strong><span>VILLES CIBLÉES</span></div><div><strong>09</strong><span>ZONES DE RÉPARTITION</span></div></div>
      </section>
      <section class="scl-golden-map-workspace" aria-label="Carte Google Maps des points de distribution SIÈCLE">
        <div class="scl-golden-map-toolbar"><div><span class="scl-event-eyebrow">CARTE GOOGLE · POINTS RÉELS</span><h2>Explorer les dépôts.</h2></div><div class="scl-golden-map-layers" role="group" aria-label="Type de distribution"><button type="button" class="is-active" data-golden-layer="flyers" aria-pressed="true">Flyers <small>10 000 ciblés</small></button><button type="button" data-golden-layer="cards" aria-pressed="false">Golden Cards <small>Suivi séparé</small></button></div></div>
        <div data-golden-flyers-mode>
          <div class="scl-golden-map-main scl-golden-map-google-main">
            <div class="scl-golden-map-canvas-wrap scl-golden-map-google-wrap">
              <div class="scl-golden-map-canvas-head"><span>MOSELLE · MEURTHE-ET-MOSELLE</span><span>GOOGLE MAPS · INTERACTIF</span></div>
              <div class="scl-golden-google-map" data-google-golden-map role="application" aria-label="Carte Google Maps interactive des villes et commerces partenaires"></div>
              <div class="scl-golden-map-map-notice" data-google-map-notice><strong>Carte Google Maps en attente de configuration</strong><span>La clé Google Maps sera ajoutée dans le fichier de configuration du site. Les villes et les commerces confirmés apparaîtront ensuite sur la carte.</span></div>
              <div class="scl-golden-map-legend"><span><i class="is-city"></i> Ville ciblée</span><span><i></i> Commerce ayant reçu une distribution</span></div>
            </div>
            <aside class="scl-golden-map-detail" aria-live="polite" data-golden-map-detail>
              <span class="scl-event-eyebrow">VILLE SÉLECTIONNÉE · MOSELLE</span><h3 data-city-name>Metz</h3><div class="scl-golden-map-detail-count"><strong data-city-count>0</strong><span data-city-count-label>COMMERCE(S) AYANT REÇU DES FLYERS</span></div>
              <p data-city-zone>Bassin messin · Moselle</p>
              <div class="scl-golden-map-store-list" data-city-store-list><div class="scl-golden-map-empty-stores"><strong>Aucun dépôt confirmé pour le moment.</strong><span>Les commerces apparaîtront ici après réception réelle des flyers et validation de leur affichage public.</span></div></div>
              <p class="scl-golden-map-detail-note">Les points de commerce sont publiés uniquement après confirmation du dépôt et autorisation du lieu.</p>
              <a class="scl-golden-map-open-google" data-open-google-map href="https://www.google.com/maps/search/?api=1&amp;query=Metz%2C%20France" target="_blank" rel="noopener">Ouvrir cette ville dans Google Maps ↗</a>
            </aside>
          </div>
          <div class="scl-golden-map-filterbar"><div><span class="scl-event-eyebrow">CHOISIR UNE VILLE</span><h3>Explorer les 21 villes ciblées.</h3></div><div class="scl-golden-map-filters" role="group" aria-label="Filtrer par département"><button type="button" class="is-active" data-map-filter="all" aria-pressed="true">Toutes</button><button type="button" data-map-filter="moselle" aria-pressed="false">Moselle</button><button type="button" data-map-filter="meurthe" aria-pressed="false">Meurthe-et-Moselle</button></div></div>
          <label class="scl-golden-map-search"><span>RECHERCHER UNE VILLE</span><input type="search" id="sclGoldenMapSearch" placeholder="Ex. Metz, Thionville, Nancy…" autocomplete="off"></label>
          <div class="scl-golden-city-grid" data-golden-city-grid>${cityButtons}</div>
          <p class="scl-golden-map-no-results" data-golden-map-no-results hidden>Aucune ville ne correspond à cette recherche.</p>
        </div>
        <div class="scl-golden-cards-separate" data-golden-cards-mode hidden><div class="scl-golden-cards-separate-mark">SCL</div><span class="scl-event-eyebrow">SUIVI INDÉPENDANT</span><h3>Les Golden Cards ont leur propre suivi.</h3><p>Sélectionne l'onglet Golden Cards pour afficher uniquement les commerces ayant reçu des cartes. Les quantités et les points sont suivis séparément des flyers.</p><small>SEULS LES DÉPÔTS RÉELLEMENT EFFECTUÉS ET AUTORISÉS SERONT VISIBLES.</small></div>
      </section>
      <section class="scl-golden-map-timeline"><div><span class="scl-event-eyebrow">DÉPLOIEMENT ENVISAGÉ</span><h2>Trois vagues.<br><em>Un même territoire.</em></h2><p>Le calendrier de distribution sera ajusté en fonction des autorisations et des retours du terrain.</p></div><div class="scl-golden-map-waves"><article><b>01</b><div><strong>Septembre 2027</strong><span>Ouverture prévue de la Golden Map et première vague de distribution.</span></div></article><article><b>02</b><div><strong>Octobre 2027</strong><span>Extension vers de nouveaux points autorisés et mise à jour des zones actives.</span></div></article><article><b>03</b><div><strong>Novembre 2027</strong><span>Renforcement des secteurs les plus efficaces. La carte restera consultable après le 15 novembre.</span></div></article></div></section>
      <section class="scl-golden-map-note"><span class="scl-event-eyebrow">TRANSPARENCE DES INFORMATIONS</span><p>Les 10 000 flyers représentent un objectif de répartition, pas un volume déjà distribué. Les magasins ne seront jamais ajoutés automatiquement parce qu'ils existent sur Google Maps : chaque point doit correspondre à un dépôt réellement effectué. Les photos proviendront de Google Places lorsqu'un identifiant Google du commerce sera renseigné, avec les attributions photo nécessaires.</p></section>
      <section class="scl-event-next-links"><a href="#event-golden-card">Découvrir les Golden Cards ↗</a><a href="#event-calendar">Retour au calendrier ↗</a><a href="#grand-show">Retour au Grand Show ↗</a></section>
    </div>`;
  }

  async function loadGoldenMapLocations() {
    try {
      const response = await fetch('data/golden-map-locations.json', { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      return Array.isArray(payload.locations) ? payload.locations : [];
    } catch (error) {
      console.warn('Golden Map: impossible de lire data/golden-map-locations.json', error);
      return [];
    }
  }

  function loadGoogleMapsScript(apiKey) {
    if (window.google?.maps?.importLibrary) return Promise.resolve(window.google.maps);
    if (window.__sclGoogleMapsPromise) return window.__sclGoogleMapsPromise;
    window.__sclGoogleMapsPromise = new Promise((resolve, reject) => {
      const callbackName = '__sclGoogleMapsReady';
      const timeout = window.setTimeout(() => reject(new Error('Google Maps ne répond pas. Vérifie la clé API, les API activées et la facturation.')), 18000);
      window[callbackName] = () => { window.clearTimeout(timeout); resolve(window.google.maps); };
      const script = document.createElement('script');
      script.async = true;
      script.defer = true;
      script.dataset.sclGoogleMaps = 'true';
      script.onerror = () => { window.clearTimeout(timeout); reject(new Error('Le chargement de Google Maps a échoué. Vérifie la clé API et les restrictions de domaine.')); };
      script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&v=weekly&loading=async&callback=${callbackName}`;
      document.head.appendChild(script);
    });
    return window.__sclGoogleMapsPromise;
  }

  function setupGoldenMap() {
    const root = document.querySelector('.scl-golden-map-page');
    if (!root || root.dataset.googleMapReady === 'true') return;
    root.dataset.googleMapReady = 'true';
    const config = window.SIECLE_GOOGLE_MAPS_CONFIG || {};
    const mapContainer = root.querySelector('[data-google-golden-map]');
    const notice = root.querySelector('[data-google-map-notice]');
    const cityById = Object.fromEntries(goldenMapCities.map(city => [city.id, city]));
    const zoneById = goldenMapZoneById;
    const cityCards = [...root.querySelectorAll('[data-map-city-card]')];
    const filterButtons = [...root.querySelectorAll('[data-map-filter]')];
    const layerButtons = [...root.querySelectorAll('[data-golden-layer]')];
    let selectedCityId = 'metz';
    let layer = 'flyers';
    let filter = 'all';
    let locations = [];
    let map = null;
    let AdvancedMarkerElement = null;
    let Place = null;
    let cityMarkers = new Map();
    let storeMarkers = new Map();

    const isPubliclyDistributed = record => record && record.status === 'distributed' && record.publicListing === true;
    const quantityForLayer = record => Number(layer === 'cards' ? record.goldenCardsReceived : record.flyersReceived) || 0;
    const visibleStoresForCity = cityId => locations.filter(record => record.cityId === cityId && isPubliclyDistributed(record) && quantityForLayer(record) > 0);

    const showNotice = (title, body, isError = false) => {
      notice.hidden = false;
      notice.classList.toggle('is-error', isError);
      notice.innerHTML = `<strong>${esc(title)}</strong><span>${esc(body)}</span>`;
    };

    const renderStoreList = async city => {
      const list = root.querySelector('[data-city-store-list]');
      const stores = visibleStoresForCity(city.id);
      const count = stores.length;
      const total = stores.reduce((sum, record) => sum + quantityForLayer(record), 0);
      root.querySelector('[data-city-count]').textContent = goldenMapFmt(count);
      root.querySelector('[data-city-count-label]').textContent = `COMMERCE(S) · ${layer === 'cards' ? 'GOLDEN CARDS' : 'FLYERS'} CONFIRMÉ(S)`;
      root.querySelector('[data-city-name]').textContent = city.name;
      root.querySelector('[data-city-zone]').textContent = `${zoneById[city.zoneId].name} · ${city.department === 'moselle' ? 'Moselle' : 'Meurthe-et-Moselle'} · ${goldenMapFmt(total)} ${layer === 'cards' ? 'Golden Cards' : 'flyers'} déclarés`;
      const openLink = root.querySelector('[data-open-google-map]');
      openLink.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${city.name}, France`)}`;
      if (!stores.length) {
        list.innerHTML = `<div class="scl-golden-map-empty-stores"><strong>Aucun dépôt confirmé pour le moment.</strong><span>Cette ville sera mise à jour dès qu'un commerce aura réellement reçu des ${layer === 'cards' ? 'Golden Cards' : 'flyers'} et accepté d'apparaître sur la carte.</span></div>`;
        return;
      }
      list.innerHTML = stores.map((record, index) => `<article class="scl-golden-store-card" data-store-card="${esc(record.id)}">
        <div class="scl-golden-store-photo" data-store-photo><span>PHOTO GOOGLE PLACES<br>CHARGEMENT À LA DEMANDE</span></div>
        <div class="scl-golden-store-copy"><span class="scl-event-eyebrow">DÉPÔT CONFIRMÉ · ${layer === 'cards' ? 'GOLDEN CARD' : 'FLYERS'}</span><strong>${esc(record.storeName || 'Commerce partenaire')}</strong><small>${esc(record.address || city.name)}</small><b>${goldenMapFmt(quantityForLayer(record))} ${layer === 'cards' ? 'cartes reçues' : 'flyers reçus'}</b><small>${esc(record.distributedAt || 'Date à renseigner')}</small><button type="button" data-focus-store="${esc(record.id)}">Voir le point sur la carte ↗</button></div>
      </article>`).join('');
      list.querySelectorAll('[data-focus-store]').forEach(button => button.addEventListener('click', () => focusStore(button.dataset.focusStore)));
      // Google Places photos are fetched on demand and never persisted by the site.
      if (Place) {
        for (const record of stores) {
          const photoHost = list.querySelector(`[data-store-card="${CSS.escape(String(record.id))}"] [data-store-photo]`);
          if (!photoHost || !record.googlePlaceId) continue;
          try {
            const place = new Place({ id: record.googlePlaceId });
            await place.fetchFields({ fields: ['displayName', 'photos', 'googleMapsURI'] });
            if (place.photos?.length) {
              const photo = place.photos[0];
              const image = document.createElement('img');
              image.src = photo.getURI({ maxWidth: 720, maxHeight: 480 });
              image.alt = `Photo de ${place.displayName || record.storeName || 'commerce partenaire'}`;
              photoHost.replaceChildren(image);
              if (photo.authorAttributions?.length) {
                const attribution = document.createElement('small');
                attribution.className = 'scl-google-photo-attribution';
                photo.authorAttributions.forEach((author, index) => {
                  if (index) attribution.append(document.createTextNode(' · '));
                  if (author.uri) {
                    const link = document.createElement('a'); link.href = author.uri; link.target = '_blank'; link.rel = 'noopener'; link.textContent = author.displayName || 'Crédit photo Google'; attribution.append(link);
                  } else attribution.append(document.createTextNode(author.displayName || 'Crédit photo Google'));
                });
                photoHost.append(attribution);
              }
              const storeCard = list.querySelector(`[data-store-card="${CSS.escape(String(record.id))}"]`);
              if (storeCard && place.googleMapsURI) {
                const mapLink = document.createElement('a'); mapLink.className = 'scl-golden-store-google-link'; mapLink.href = place.googleMapsURI; mapLink.target = '_blank'; mapLink.rel = 'noopener'; mapLink.textContent = 'Fiche Google Maps ↗';
                storeCard.querySelector('.scl-golden-store-copy')?.append(mapLink);
              }
            } else {
              photoHost.textContent = 'Aucune photo Google disponible';
            }
          } catch (error) {
            console.warn(`Golden Map: photo Google indisponible pour ${record.storeName}`, error);
            photoHost.textContent = 'Photo Google indisponible';
          }
        }
      } else {
        list.querySelectorAll('[data-store-photo]').forEach(host => { host.textContent = 'Photo Google disponible après configuration'; });
      }
    };

    function updateCityMarkerCounts() {
      cityMarkers.forEach((marker, cityId) => {
        const count = visibleStoresForCity(cityId).length;
        const node = marker.content;
        if (node) node.dataset.count = String(count);
      });
    }

    function clearStoreMarkers() {
      storeMarkers.forEach(marker => { marker.map = null; });
      storeMarkers.clear();
    }

    function focusStore(id) {
      const record = locations.find(item => String(item.id) === String(id));
      if (!record || !map) return;
      const marker = storeMarkers.get(String(id));
      if (marker) {
        map.panTo(marker.position);
        map.setZoom(16);
        marker.zIndex = 999;
      }
      root.querySelectorAll('.scl-golden-store-card').forEach(card => card.classList.toggle('is-focused', card.dataset.storeCard === String(id)));
    }

    async function selectCity(cityId, pan = true) {
      const city = cityById[cityId];
      if (!city) return;
      selectedCityId = cityId;
      cityCards.forEach(card => card.classList.toggle('is-selected', card.dataset.mapCityCard === cityId));
      cityMarkers.forEach((marker, id) => marker.content?.classList.toggle('is-selected', id === cityId));
      if (map && pan) { map.panTo({ lat: city.lat, lng: city.lng }); map.setZoom(12); }
      clearStoreMarkers();
      const stores = visibleStoresForCity(cityId);
      if (map && AdvancedMarkerElement) {
        stores.forEach(record => {
          const marker = new AdvancedMarkerElement({
            map,
            position: { lat: Number(record.lat), lng: Number(record.lng) },
            title: record.storeName || 'Commerce partenaire',
            content: Object.assign(document.createElement('div'), { className: 'scl-golden-store-map-pin', textContent: 'S' })
          });
          marker.addListener('click', () => focusStore(record.id));
          storeMarkers.set(String(record.id), marker);
        });
      }
      await renderStoreList(city);
      updateCityMarkerCounts();
    }

    function applyCityFilters() {
      const query = (root.querySelector('#sclGoldenMapSearch')?.value || '').trim().toLocaleLowerCase('fr');
      let visible = 0;
      const matches = city => (filter === 'all' || city.department === filter) && (!query || `${city.name} ${zoneById[city.zoneId].name}`.toLocaleLowerCase('fr').includes(query));
      cityCards.forEach(card => {
        const show = matches(cityById[card.dataset.mapCityCard]);
        card.hidden = !show;
        if (show) visible++;
      });
      cityMarkers.forEach((marker, cityId) => { marker.map = matches(cityById[cityId]) ? map : null; });
      root.querySelector('[data-golden-map-no-results]').hidden = visible > 0;
      if (!matches(cityById[selectedCityId])) {
        const first = goldenMapCities.find(matches);
        if (first) selectCity(first.id);
      }
    }

    cityCards.forEach(card => card.addEventListener('click', () => selectCity(card.dataset.mapCityCard)));
    filterButtons.forEach(button => button.addEventListener('click', () => {
      filter = button.dataset.mapFilter;
      filterButtons.forEach(item => { const active = item === button; item.classList.toggle('is-active', active); item.setAttribute('aria-pressed', String(active)); });
      applyCityFilters();
    }));
    root.querySelector('#sclGoldenMapSearch')?.addEventListener('input', applyCityFilters);
    layerButtons.forEach(button => button.addEventListener('click', async () => {
      layer = button.dataset.goldenLayer;
      layerButtons.forEach(item => { const active = item === button; item.classList.toggle('is-active', active); item.setAttribute('aria-pressed', String(active)); });
      // The same Google map is reused; the layer only changes which completed distribution records are visible.
      root.querySelector('[data-golden-flyers-mode]').hidden = false;
      root.querySelector('[data-golden-cards-mode]').hidden = true;
      await selectCity(selectedCityId, false);
    }));

    const init = async () => {
      locations = (await loadGoldenMapLocations()).filter(record => isPubliclyDistributed(record) && Number.isFinite(Number(record.lat)) && Number.isFinite(Number(record.lng)));
      if (!config.apiKey) {
        showNotice('Google Maps doit être activé', 'Ajoute la clé API dans scripts/data/google-maps-config.js. Tant que cette étape n’est pas faite, aucun fond Google ni photo de commerce ne peut être chargé.');
        await selectCity(selectedCityId, false);
        return;
      }
      try {
        await loadGoogleMapsScript(config.apiKey);
        const [{ Map }, { AdvancedMarkerElement: AdvancedMarker }, { Place: GooglePlace }] = await Promise.all([
          google.maps.importLibrary('maps'), google.maps.importLibrary('marker'), google.maps.importLibrary('places')
        ]);
        AdvancedMarkerElement = AdvancedMarker;
        Place = GooglePlace;
        map = new Map(mapContainer, {
          center: { lat: 49.075, lng: 6.48 }, zoom: 8, mapId: config.mapId || 'DEMO_MAP_ID',
          mapTypeControl: true, streetViewControl: false, fullscreenControl: true,
          clickableIcons: false, gestureHandling: 'cooperative',
          styles: [
            { elementType: 'geometry', stylers: [{ color: '#171b1b' }] },
            { elementType: 'labels.text.fill', stylers: [{ color: '#c4c6bf' }] },
            { elementType: 'labels.text.stroke', stylers: [{ color: '#101313' }] },
            { featureType: 'road', elementType: 'geometry', stylers: [{ color: '#333a39' }] },
            { featureType: 'water', elementType: 'geometry', stylers: [{ color: '#0c252c' }] },
            { featureType: 'poi', elementType: 'labels.text.fill', stylers: [{ color: '#a6a99f' }] }
          ]
        });
        goldenMapCities.forEach(city => {
          const content = document.createElement('button');
          content.type = 'button'; content.className = 'scl-golden-city-map-pin'; content.textContent = city.name;
          content.setAttribute('aria-label', `Afficher les commerces de ${city.name}`);
          const marker = new AdvancedMarkerElement({ map, position: { lat: city.lat, lng: city.lng }, title: city.name, content });
          marker.addListener('click', () => selectCity(city.id));
          cityMarkers.set(city.id, marker);
        });
        notice.hidden = true;
        applyCityFilters();
        await selectCity(selectedCityId, false);
      } catch (error) {
        console.error('Golden Map Google Maps:', error);
        showNotice('Impossible de charger Google Maps', error.message || 'Vérifie la configuration Google Maps et Places dans Google Cloud.', true);
        await selectCity(selectedCityId, false);
      }
    };
    applyCityFilters();
    init();
  }

  function ticketsDemo() {
    return `<div class="scl-event-area scl-event-info-page scl-ticket-demo-page">
      <div class="scl-ticket-demo-topline"><span class="scl-ticket-demo-pulse"></span> MODE TEST ACTIF · BILLETTERIE OUVERTE EN SIMULATION <span class="scl-ticket-demo-topline-note">AUCUN PAIEMENT RÉEL</span></div>
      ${header('ACCÈS AU GRAND SHOW · MODE DÉMONSTRATION', 'La<br><em>billetterie.</em>', 'Teste le parcours complet : salle d’attente, choix du billet, coordonnées et confirmation. L’ouverture publique est envisagée le 1er octobre 2027 à 20h00, sous réserve de validation du lieu et de la jauge. Cette démo ne vend aucun billet réel et n’envoie aucun e-mail.')}
      <section class="scl-ticket-demo-datebar"><div><span class="scl-event-eyebrow">SIÈCLE GRAND SHOW · SAMEDI 18 DÉCEMBRE 2027 · 20H00</span><strong>METZ · LIEU À CONFIRMER</strong><small>OUVERTURE PUBLIQUE ENVISAGÉE · 01.10.2027 · 20H00</small></div><div class="scl-ticket-demo-open"><i></i> VENTES OUVERTES · SIMULATION</div></section>
      <section class="scl-ticket-proposal scl-ticket-demo-prices" aria-label="Tarifs de démonstration">
        <article><span>INVITATION GOLDEN CARD</span><strong>0 €</strong><p>Sur code d’invitation valide. Code de test : GOLDEN-TEST.</p></article>
        <article><span>TARIF ÉTUDIANT</span><strong>5 €</strong><p>Sur présentation d’un justificatif étudiant valide.</p></article>
        <article class="scl-ticket-highlight"><span>PRÉVENTE GÉNÉRALE</span><strong>8 €</strong><p>Tarif de prévente envisagé.</p></article>
        <article><span>TARIF NORMAL</span><strong>10 €</strong><p>Tarif général envisagé.</p></article>
      </section>
      <section class="scl-ticket-stage-wrap">
        <div class="scl-ticket-stage-heading"><span class="scl-event-eyebrow">PARCOURS DE RÉSERVATION</span><h2>Un accès fluide.<br><em>Une entrée maîtrisée.</em></h2><p>La salle d’attente régule l’accès à la billetterie lorsque l’affluence est importante. En production, la file sera gérée côté serveur.</p></div>
        <div id="sclTicketStage" class="scl-ticket-stage" aria-live="polite"></div>
        <div class="scl-ticket-demo-controls"><span>ENVIRONNEMENT DE TEST · DONNÉES NON CONTRACTUELLES</span><button type="button" id="sclTicketReset" class="scl-ticket-reset">Réinitialiser le test ↻</button></div>
      </section>
      <section class="scl-ticket-security-note"><div class="scl-ticket-security-icon">SCL</div><div><span class="scl-event-eyebrow">SIÈCLE TICKET SECURITY</span><h3>Le billet n’apparaît jamais sur le site.</h3><p>Après une commande réelle, le billet PDF et son QR code devront être envoyés exclusivement à l’adresse e-mail du participant. Sur cette maquette, aucun QR code n’est créé, aucun paiement n’est encaissé et aucun e-mail n’est réellement envoyé.</p></div></section>
    </div>`;
  }

  function tickets() {
    return `<div class="scl-event-area scl-event-info-page scl-ticket-prelaunch-page">
      <div class="scl-ticket-prelaunch-topline"><span class="scl-ticket-demo-pulse"></span> SIÈCLE GRAND SHOW 2027 <span class="scl-ticket-prelaunch-topline-note">BILLETTERIE · OUVERTURE À VENIR</span></div>
      ${header('ACCÈS AU GRAND SHOW · OUVERTURE PROGRAMMÉE', 'La<br><em>billetterie.</em>', 'Le compte à rebours est lancé. Prépare-toi à réserver ta place pour le SIÈCLE Grand Show 2027. Les ventes ouvriront à la date prévue ci-dessous, sous réserve de confirmation du lieu, de la jauge et des conditions d’accueil.')}
      <section class="scl-ticket-demo-datebar scl-ticket-prelaunch-datebar"><div><span class="scl-event-eyebrow">SIÈCLE GRAND SHOW · SAMEDI 18 DÉCEMBRE 2027 · 20H00</span><strong>METZ · LIEU À CONFIRMER</strong><small>OUVERTURE PRÉVUE · VENDREDI 1ER OCTOBRE 2027 · 20H00 · HEURE DE PARIS</small></div><div class="scl-ticket-prelaunch-status"><i></i><span data-ticket-countdown-state>BILLETTERIE EN PRÉPARATION</span></div></section>
      <section class="scl-ticket-countdown-shell" aria-label="Compte à rebours avant l’ouverture de la billetterie">
        <div class="scl-ticket-countdown-copy"><span class="scl-event-eyebrow">LE COMPTE À REBOURS</span><h2 data-ticket-countdown-title>Le prochain rendez-vous<br><em>commence ici.</em></h2><p data-ticket-countdown-description>La billetterie ouvrira le 1er octobre 2027 à 20h00, heure de Paris.</p></div>
        <div class="scl-ticket-countdown-units" role="timer" aria-label="Temps restant avant l’ouverture de la billetterie"><div><strong data-ticket-days>—</strong><small>JOURS</small></div><div><strong data-ticket-hours>—</strong><small>HEURES</small></div><div><strong data-ticket-minutes>—</strong><small>MINUTES</small></div><div><strong data-ticket-seconds>—</strong><small>SECONDES</small></div></div>
        <div class="scl-ticket-countdown-foot"><span>01.10.2027</span><i></i><span>20:00 · EUROPE/PARIS</span><i></i><span>OUVERTURE PROGRAMMÉE</span></div>
      </section>
      <section class="scl-ticket-proposal scl-ticket-demo-prices scl-ticket-prelaunch-prices" aria-label="Tarifs envisagés">
        <article><span>INVITATION GOLDEN CARD</span><strong>0 €</strong><p>Sur invitation valide. Modalités et règlement à confirmer.</p></article>
        <article><span>TARIF ÉTUDIANT</span><strong>5 €</strong><p>Tarif envisagé, sur présentation d’un justificatif valide.</p></article>
        <article class="scl-ticket-highlight"><span>PRÉVENTE GÉNÉRALE</span><strong>8 €</strong><p>Tarif envisagé pour la période de prévente.</p></article>
        <article><span>TARIF NORMAL</span><strong>10 €</strong><p>Tarif général envisagé après la prévente.</p></article>
      </section>
      <section class="scl-ticket-prelaunch-info"><div><span class="scl-event-eyebrow">AVANT L’OUVERTURE</span><h2>Une réservation simple.<br><em>Un billet sécurisé.</em></h2><p>Lors de l’ouverture effective, l’accès à la réservation sera annoncé ici. Chaque billet sera destiné à être envoyé par e-mail après confirmation de la commande. Il ne sera pas affiché sur le site ni dans l’espace client.</p></div><div class="scl-ticket-prelaunch-steps"><article><b>01</b><span><strong>Accès à la billetterie</strong><small>Une salle d’attente pourra réguler l’affluence au lancement.</small></span></article><article><b>02</b><span><strong>Réservation & paiement</strong><small>Les tarifs, le stock et les moyens de paiement seront confirmés avant l’ouverture.</small></span></article><article><b>03</b><span><strong>Billet par e-mail</strong><small>Le billet et son QR code seront envoyés uniquement à l’adresse de réception.</small></span></article></div></section>
      <section class="scl-ticket-security-note"><div class="scl-ticket-security-icon">SCL</div><div><span class="scl-event-eyebrow">SIÈCLE TICKET SECURITY</span><h3>Le billet n’apparaîtra jamais sur le site.</h3><p>Le compte à rebours de cette page est réel et se met à jour chaque seconde. Il ne déclenche pas automatiquement les ventes : l’ouverture effective nécessitera une activation par SIÈCLE après validation du lieu, de la jauge, des tarifs et du système de paiement.</p></div></section>
      <section class="scl-event-next-links scl-ticket-prelaunch-links"><a href="#grand-show">Découvrir le Grand Show ↗</a><a href="#event-calendar">Consulter le calendrier 2027 ↗</a></section>
    </div>`;
  }

  function setupTicketCountdown() {
    const deadline = Date.parse('2027-10-01T20:00:00+02:00'); // 20h00 Europe/Paris (CEST)
    const nodes = {
      days: document.querySelector('[data-ticket-days]'),
      hours: document.querySelector('[data-ticket-hours]'),
      minutes: document.querySelector('[data-ticket-minutes]'),
      seconds: document.querySelector('[data-ticket-seconds]'),
      state: document.querySelector('[data-ticket-countdown-state]'),
      title: document.querySelector('[data-ticket-countdown-title]'),
      description: document.querySelector('[data-ticket-countdown-description]')
    };
    if (!nodes.days || !nodes.hours || !nodes.minutes || !nodes.seconds) return;

    const pad = value => String(value).padStart(2, '0');
    function update() {
      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        nodes.days.textContent = '00';
        nodes.hours.textContent = '00';
        nodes.minutes.textContent = '00';
        nodes.seconds.textContent = '00';
        if (nodes.state) nodes.state.textContent = 'DATE D’OUVERTURE PRÉVUE ATTEINTE';
        if (nodes.title) nodes.title.innerHTML = 'La date prévue est arrivée.<br><em>Activation en attente.</em>';
        if (nodes.description) nodes.description.textContent = 'La billetterie ne sera ouverte qu’après confirmation du lieu, de la jauge et activation explicite des ventes par SIÈCLE.';
        if (ticketCountdownInterval) { clearInterval(ticketCountdownInterval); ticketCountdownInterval = null; }
        return;
      }
      const totalSeconds = Math.floor(remaining / 1000);
      const days = Math.floor(totalSeconds / 86400);
      const hours = Math.floor((totalSeconds % 86400) / 3600);
      const minutes = Math.floor((totalSeconds % 3600) / 60);
      const seconds = totalSeconds % 60;
      nodes.days.textContent = String(days);
      nodes.hours.textContent = pad(hours);
      nodes.minutes.textContent = pad(minutes);
      nodes.seconds.textContent = pad(seconds);
    }
    update();
    if (!ticketCountdownInterval) ticketCountdownInterval = window.setInterval(update, 1000);
  }

  function setupTicketDemo() {
    const stage = document.getElementById('sclTicketStage');
    const resetButton = document.getElementById('sclTicketReset');
    if (!stage || !resetButton) return;

    const prices = { golden: 0, student: 5, presale: 8, standard: 10 };
    const labels = { golden: 'Invitation Golden Card', student: 'Tarif étudiant', presale: 'Prévente générale', standard: 'Tarif normal' };
    const queueStorageKey = 'scl-ticket-demo-queue-v14';
    let queueSeconds = 14;
    let queueNumber = String(Math.floor(100 + Math.random() * 800)).padStart(4, '0');
    let queueStartedAt = null;
    let buyerDetails = null;
    let orderReference = '';

    function readQueueState() { try { return JSON.parse(sessionStorage.getItem(queueStorageKey) || 'null'); } catch { return null; } }
    function saveQueueState(state) { try { sessionStorage.setItem(queueStorageKey, JSON.stringify(state)); } catch {} }
    function clearQueueState() { try { sessionStorage.removeItem(queueStorageKey); } catch {} }

    const money = value => new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: 2 }).format(value);
    const stopQueue = () => { if (ticketQueueInterval) { clearInterval(ticketQueueInterval); ticketQueueInterval = null; } };

    function renderStart() {
      stopQueue();
      clearQueueState();
      queueStartedAt = null;
      stage.innerHTML = `<div class="scl-ticket-stage-card scl-ticket-stage-start">
        <div class="scl-ticket-stage-card-copy"><span class="scl-ticket-step">ÉTAPE 01 / 03</span><span class="scl-ticket-stage-kicker">ACCÈS À LA BILLETTERIE</span><h3>Avant d’entrer,<br><em>prends ta place dans la file.</em></h3><p>La salle d’attente protège la billetterie pendant les périodes de forte affluence. Rejoins la file pour lancer le parcours de démonstration.</p><button class="scl-ticket-primary" id="sclJoinQueue" type="button">Rejoindre la salle d’attente <span>↗</span></button></div>
        <div class="scl-ticket-stage-art"><div class="scl-ticket-stage-ring"></div><span>SIÈCLE</span><b>WAITING<br>ROOM</b><small>GRAND SHOW · 2027</small></div>
      </div>
      <div class="scl-ticket-stage-foot"><span>FILE D’ATTENTE VIRTUELLE</span><span>ACCÈS PROGRESSIF · TEST LOCAL</span></div>`;
      stage.querySelector('#sclJoinQueue').addEventListener('click', startQueue);
    }

    function renderQueue() {
      const progress = Math.max(0, Math.min(100, ((14 - queueSeconds) / 14) * 100));
      stage.innerHTML = `<div class="scl-ticket-stage-card scl-ticket-queue-card">
        <div class="scl-ticket-queue-header"><span class="scl-ticket-step">ÉTAPE 01 / 03</span><span class="scl-ticket-live-dot">FILE ACTIVE · SIMULATION</span></div>
        <span class="scl-ticket-stage-kicker">SALLE D’ATTENTE SIÈCLE</span><h3>Votre accès<br><em>se prépare.</em></h3>
        <div class="scl-ticket-queue-metrics"><div><small>NUMÉRO DE FILE</small><strong>#${queueNumber}</strong></div><div><small>TEMPS INDICATIF</small><strong id="sclQueueTimer">00:${String(queueSeconds).padStart(2, '0')}</strong></div></div>
        <div class="scl-ticket-progress"><div class="scl-ticket-progress-label"><span>PROGRESSION DE LA FILE</span><b id="sclQueuePercent">${Math.round(progress)}%</b></div><div class="scl-ticket-progress-track"><span id="sclQueueProgress" style="width:${progress}%"></span></div></div>
        <p>Garde cette page ouverte. Dans cette maquette, la file avance automatiquement en quelques secondes.</p>
        <div class="scl-ticket-queue-actions"><button class="scl-ticket-primary" type="button" id="sclFastForward">Passer à l’accès · test accéléré ↗</button><button class="scl-ticket-secondary" type="button" id="sclLeaveQueue">Quitter la file</button></div>
      </div>
      <div class="scl-ticket-stage-foot"><span>POSITION CONSERVÉE SI VOUS ACTUALISEZ CET ONGLET</span><span>AUCUNE PLACE N’EST RÉSERVÉE À CE STADE</span></div>`;
      stage.querySelector('#sclFastForward').addEventListener('click', admitFromQueue);
      stage.querySelector('#sclLeaveQueue').addEventListener('click', renderStart);
    }

    function updateQueue() {
      const elapsed = queueStartedAt ? Math.floor((Date.now() - queueStartedAt) / 1000) : 0;
      queueSeconds = Math.max(0, 14 - elapsed);
      const timer = stage.querySelector('#sclQueueTimer');
      const progress = stage.querySelector('#sclQueueProgress');
      const percent = stage.querySelector('#sclQueuePercent');
      if (timer) timer.textContent = `00:${String(queueSeconds).padStart(2, '0')}`;
      const value = Math.round(((14 - queueSeconds) / 14) * 100);
      if (progress) progress.style.width = `${value}%`;
      if (percent) percent.textContent = `${value}%`;
      if (queueSeconds <= 0) admitFromQueue();
    }

    function startQueue() {
      stopQueue();
      queueSeconds = 14;
      queueNumber = String(Math.floor(100 + Math.random() * 800)).padStart(4, '0');
      queueStartedAt = Date.now();
      saveQueueState({ status: 'queue', queueNumber, startedAt: queueStartedAt });
      renderQueue();
      ticketQueueInterval = window.setInterval(updateQueue, 1000);
    }

    function renderAdmitted() {
      stopQueue();
      saveQueueState({ status: 'admitted', queueNumber });
      stage.innerHTML = `<div class="scl-ticket-stage-card scl-ticket-admitted">
        <span class="scl-ticket-step">ÉTAPE 02 / 03</span><div class="scl-ticket-admitted-mark">✓</div><span class="scl-ticket-stage-kicker">ACCÈS AUTORISÉ</span><h3>La billetterie<br><em>est à vous.</em></h3><p>La salle d’attente vous a laissé passer. Vous pouvez maintenant choisir votre billet de démonstration.</p><div class="scl-ticket-admitted-meta"><span>FILE #${queueNumber}</span><span>ACCÈS TEST · VALIDE POUR CETTE SESSION</span></div><button class="scl-ticket-primary" type="button" id="sclOpenCheckout">Accéder aux billets <span>↗</span></button>
      </div>`;
      stage.querySelector('#sclOpenCheckout').addEventListener('click', renderCheckout);
    }

    function admitFromQueue() { renderAdmitted(); }

    function renderCheckout() {
      stopQueue();
      clearQueueState();
      stage.innerHTML = `<div class="scl-ticket-stage-card scl-ticket-checkout-card">
        <div class="scl-ticket-checkout-head"><div><span class="scl-ticket-step">ÉTAPE 02 / 03</span><span class="scl-ticket-stage-kicker">CHOIX DU BILLET</span><h3>Réserver<br><em>votre accès.</em></h3></div><div class="scl-ticket-secure-label">SCL · DEMO CHECKOUT</div></div>
        <form id="sclTicketCheckout" class="scl-ticket-checkout-form">
          <div class="scl-ticket-form-grid">
            <label>Type de billet<select name="ticketType" id="sclTicketType" required><option value="presale">Prévente générale — 8 €</option><option value="student">Tarif étudiant — 5 €</option><option value="standard">Tarif normal — 10 €</option><option value="golden">Invitation Golden Card — 0 €</option></select></label>
            <label>Quantité<select name="quantity" id="sclTicketQuantity"><option value="1">1 billet</option><option value="2">2 billets</option><option value="3">3 billets</option><option value="4">4 billets</option></select></label>
            <label>Prénom<input name="firstName" autocomplete="given-name" required maxlength="60" placeholder="Votre prénom"></label>
            <label>Nom<input name="lastName" autocomplete="family-name" required maxlength="60" placeholder="Votre nom"></label>
            <label class="scl-ticket-full-field">Adresse e-mail de réception<input name="email" type="email" autocomplete="email" required maxlength="120" placeholder="nom@exemple.fr"><small>En production, le billet serait envoyé exclusivement à cette adresse.</small></label>
            <label class="scl-ticket-full-field" id="sclGoldenCodeField" hidden>Code d’invitation Golden Card (test)<input name="goldenCode" placeholder="GOLDEN-TEST" autocomplete="off"><small>Code fictif valable uniquement dans cette démonstration.</small></label>
          </div>
          <div class="scl-ticket-order-summary"><div><span>VOTRE SÉLECTION</span><b id="sclTicketLineLabel">Prévente générale × 1</b></div><strong id="sclTicketTotal">8,00 €</strong></div>
          <div class="scl-ticket-demo-warning"><b>PAIEMENT SIMULÉ</b><span>Aucune carte bancaire ne sera demandée. Ce bouton ne déclenche aucun paiement réel.</span></div>
          <button class="scl-ticket-primary scl-ticket-pay-button" type="submit">Simuler le paiement <span>↗</span></button>
        </form>
      </div>`;

      const form = stage.querySelector('#sclTicketCheckout');
      const type = stage.querySelector('#sclTicketType');
      const quantity = stage.querySelector('#sclTicketQuantity');
      const total = stage.querySelector('#sclTicketTotal');
      const lineLabel = stage.querySelector('#sclTicketLineLabel');
      const goldenField = stage.querySelector('#sclGoldenCodeField');
      function updateSummary() {
        const key = type.value;
        const qty = Number(quantity.value);
        total.textContent = money(prices[key] * qty);
        lineLabel.textContent = `${labels[key]} × ${qty}`;
        goldenField.hidden = key !== 'golden';
        goldenField.querySelector('input').required = key === 'golden';
      }
      type.addEventListener('change', updateSummary);
      quantity.addEventListener('change', updateSummary);
      updateSummary();

      form.addEventListener('submit', event => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        const data = new FormData(form);
        const ticketType = data.get('ticketType');
        if (ticketType === 'golden' && String(data.get('goldenCode')).trim().toUpperCase() !== 'GOLDEN-TEST') {
          form.querySelector('[name="goldenCode"]').setCustomValidity('Pour ce test, utilise le code GOLDEN-TEST.');
          form.querySelector('[name="goldenCode"]').reportValidity();
          form.querySelector('[name="goldenCode"]').addEventListener('input', e => e.target.setCustomValidity(''), { once: true });
          return;
        }
        buyerDetails = {
          firstName: String(data.get('firstName')).trim(),
          lastName: String(data.get('lastName')).trim(),
          email: String(data.get('email')).trim(),
          kind: ticketType,
          quantity: Number(data.get('quantity')),
          amount: prices[ticketType] * Number(data.get('quantity'))
        };
        orderReference = `SCL-DEMO-${Math.floor(100000 + Math.random() * 899999)}`;
        renderConfirmation();
      });
    }

    function renderConfirmation(resend = false) {
      stopQueue();
      if (!buyerDetails) return renderStart();
      const fullName = esc(`${buyerDetails.firstName} ${buyerDetails.lastName}`);
      const email = esc(buyerDetails.email);
      stage.innerHTML = `<div class="scl-ticket-stage-card scl-ticket-confirmation-card">
        <span class="scl-ticket-step">ÉTAPE 03 / 03</span><div class="scl-ticket-confirmation-mark">✓</div><span class="scl-ticket-stage-kicker">COMMANDE DE TEST CONFIRMÉE</span><h3>Merci ${fullName}.<br><em>Votre demande est terminée.</em></h3>
        <div class="scl-ticket-confirmation-details"><div><small>RÉFÉRENCE DE TEST</small><b>${orderReference}</b></div><div><small>TYPE DE BILLET</small><b>${esc(labels[buyerDetails.kind])} · ${buyerDetails.quantity}</b></div><div><small>MONTANT SIMULÉ</small><b>${money(buyerDetails.amount)}</b></div></div>
        <div class="scl-ticket-email-result"><span class="scl-ticket-email-icon">✉</span><div><b>${resend ? 'Renvoi simulé effectué' : 'E-mail de billet simulé'}</b><p>Destinataire : ${email}</p><small>Aucun e-mail réel n’a été envoyé. Aucun billet PDF ni QR code n’est affiché ou généré dans cette maquette.</small></div></div>
        <div class="scl-ticket-confirmation-actions"><button class="scl-ticket-secondary" type="button" id="sclResendMail">Tester le renvoi d’e-mail</button><button class="scl-ticket-primary" type="button" id="sclNewTicketTest">Recommencer un test ↻</button></div>
      </div>`;
      stage.querySelector('#sclResendMail').addEventListener('click', () => renderConfirmation(true));
      stage.querySelector('#sclNewTicketTest').addEventListener('click', () => { buyerDetails = null; orderReference = ''; renderStart(); });
    }

    resetButton.addEventListener('click', () => { buyerDetails = null; orderReference = ''; renderStart(); });
    const savedQueue = readQueueState();
    if (savedQueue?.status === 'queue' && savedQueue.startedAt && savedQueue.queueNumber) {
      queueNumber = String(savedQueue.queueNumber);
      queueStartedAt = Number(savedQueue.startedAt);
      queueSeconds = Math.max(0, 14 - Math.floor((Date.now() - queueStartedAt) / 1000));
      if (queueSeconds <= 0) renderAdmitted();
      else { renderQueue(); ticketQueueInterval = window.setInterval(updateQueue, 1000); }
    } else if (savedQueue?.status === 'admitted' && savedQueue.queueNumber) {
      queueNumber = String(savedQueue.queueNumber);
      renderAdmitted();
    } else {
      renderStart();
    }
  }

  function support() {
    return `<div class="scl-event-area scl-support-page">
      <section class="scl-support-hero">
        <div class="scl-support-hero-copy">
          <span class="scl-event-eyebrow">SOUTIEN PARTICIPATIF · ÉDITION 2027</span>
          <h1>Aidez-nous à<br><em>faire la scène.</em></h1>
          <p>Le SIÈCLE Grand Show est un projet indépendant qui se construit étape par étape. En apportant une contribution, tu peux nous aider à donner vie à cette soirée dédiée à la mode, à la créativité et aux talents.</p>
          <div class="scl-support-hero-actions"><a class="scl-event-button" href="#support-how">Comprendre le soutien <span>↘</span></a><a class="scl-event-text-link" href="#grand-show">Découvrir le Grand Show ↗</a></div>
          <div class="scl-support-date"><b>18</b><span><strong>DÉCEMBRE 2027</strong><small>SIÈCLE GRAND SHOW · 20H00</small></span></div>
        </div>
        <aside class="scl-support-hero-art" aria-label="Scène de défilé SIÈCLE éclairée">
          <span class="scl-support-art-index">SCL · SUPPORT / 2027</span>
          <div class="scl-support-light"></div><div class="scl-support-stage"></div>
          <div class="scl-support-art-mark"><small>TIME LEAVES A MARK.</small><strong>MAKE<br>IT <em>REAL.</em></strong><span>EVERY CONTRIBUTION COUNTS</span></div>
          <span class="scl-support-art-foot">MODE · CRÉATIVITÉ · TALENTS</span>
        </aside>
      </section>

      <section class="scl-support-intro" id="support-how">
        <div><span class="scl-event-eyebrow">POURQUOI NOUS SOUTENIR ?</span><h2>Un projet ambitieux.<br><em>Une aventure collective.</em></h2></div>
        <div><p>Organiser un événement de cette ampleur demande des moyens humains, techniques et logistiques. Le soutien de celles et ceux qui croient au projet peut contribuer à rendre cette première édition possible.</p><p>Chaque participation compte, quel que soit son montant. Il n'y a pas de contribution trop petite : l'essentiel est de prendre part à une aventure que nous construisons avec sérieux et transparence.</p></div>
      </section>

      <section class="scl-support-amounts">
        <div class="scl-support-section-head"><div><span class="scl-event-eyebrow">CHACUN À SA MESURE</span><h2>Un geste qui<br><em>fait avancer le projet.</em></h2></div><p>Voici des exemples de montants envisagés pour la future collecte. Le montant restera libre au moment de son ouverture.</p></div>
        <div class="scl-support-amount-grid">
          <article><span>01 · PREMIER GESTE</span><strong>5 €</strong><p>Un premier coup de pouce pour accompagner le lancement du projet.</p></article>
          <article><span>02 · PARTICIPER</span><strong>10 €</strong><p>Contribuer aux premières dépenses de préparation de l'événement.</p></article>
          <article class="is-featured"><span>03 · ENCOURAGER</span><strong>20 €</strong><p>Renforcer le budget consacré à la réalisation du Grand Show.</p></article>
          <article><span>04 · SOUTENIR</span><strong>50 €</strong><p>Apporter un soutien plus important à la production de la soirée.</p></article>
          <article><span>05 · CONTRIBUER</span><strong>100 €</strong><p>Participer plus largement à cette première édition.</p></article>
          <article class="scl-support-amount-free"><span>06 · À TON RYTHME</span><strong>Montant libre</strong><p>Choisir la somme qui te convient, selon tes moyens et ton envie de soutenir le projet.</p></article>
        </div>
        <p class="scl-support-amount-note">Montants proposés à titre indicatif. Ils ne constituent pas encore une grille de paiement active.</p>
      </section>

      <section class="scl-support-use">
        <div class="scl-support-use-art"><span class="scl-event-eyebrow">LA CONSTRUCTION DU SHOW</span><strong>FROM<br><em>IDEA</em><br>TO STAGE.</strong><small>SIÈCLE GRAND SHOW · 2027</small></div>
        <div class="scl-support-use-copy"><span class="scl-event-eyebrow">À QUOI SERVIRONT LES CONTRIBUTIONS ?</span><h2>Faire vivre<br><em>l'expérience.</em></h2><p>Les sommes collectées seront destinées au budget de réalisation du SIÈCLE Grand Show. Les postes précis et leur répartition seront publiés lorsque le budget définitif sera établi.</p>
          <div class="scl-support-use-list"><div><b>01</b><span><strong>Le lieu & l'accueil</strong><small>Préparation du lieu, aménagement et accueil du public.</small></span></div><div><b>02</b><span><strong>La scène & la scénographie</strong><small>Décor, mise en scène, mobilier et éléments visuels.</small></span></div><div><b>03</b><span><strong>Le son & la lumière</strong><small>Équipements et moyens techniques nécessaires au show.</small></span></div><div><b>04</b><span><strong>La captation & le live</strong><small>Images, retransmission et partage des temps forts.</small></span></div><div><b>05</b><span><strong>L'organisation</strong><small>Coordination, logistique et préparation des équipes.</small></span></div></div>
        </div>
      </section>

      <section class="scl-support-transparency">
        <span class="scl-event-eyebrow">ENGAGEMENT DE TRANSPARENCE</span><h2>Un soutien clair.<br><em>Une utilisation expliquée.</em></h2>
        <p>Avant l'ouverture de la collecte, SIÈCLE précisera l'objectif financier, la plateforme utilisée, les conditions de contribution et les éventuelles contreparties. Pendant la campagne, les informations disponibles sur l'avancement et l'utilisation du budget seront communiquées de manière claire.</p>
        <div class="scl-support-transparency-points"><span><b>01</b> Objectif publié avant l'ouverture</span><span><b>02</b> Modalités précisées à l'avance</span><span><b>03</b> Bilan présenté après l'événement</span></div>
      </section>

      <section class="scl-support-status-panel">
        <div><span class="scl-event-eyebrow">OUVERTURE DE LA COLLECTE</span><h2>La page est prête.<br><em>La collecte se prépare.</em></h2><p>Le paiement en ligne n'est pas encore activé. Nous choisirons une plateforme de collecte et publierons les modalités complètes avant d'accepter la moindre contribution.</p></div>
        <div class="scl-support-status"><span class="scl-support-status-dot"></span><strong>OUVERTURE PROCHAINEMENT</strong><small>AUCUN PAIEMENT N'EST POSSIBLE POUR LE MOMENT</small></div>
      </section>
      <div class="scl-event-next-links"><a href="#grand-show">Découvrir le SIÈCLE Grand Show ↗</a><a href="#events">Retour aux événements ↗</a><a href="#event-calendar">Consulter le calendrier 2027 ↗</a></div>
    </div>`;
  }

  function live() {
    return `<div class="scl-event-area scl-event-info-page">${header('À DISTANCE · DIFFUSION ENVISAGÉE', 'Le<br><em>Live.</em>', 'Suivre les moments forts du SIÈCLE Grand Show, même sans être présent à Metz.')}
      <section class="scl-live-layout"><div class="scl-live-screen"><div class="scl-live-screen-mark">SCL</div><span>SIÈCLE GRAND SHOW</span><b>LIVE</b><small>18 DECEMBER 2027 · 20:00</small><i>DIFFUSION À VENIR</i></div><div class="scl-live-copy"><span class="scl-event-eyebrow">UNE PRODUCTION SOBRE</span><h2>Simple.<br><em>Propre. Fiable.</em></h2><p>Le principe retenu est une diffusion légère : une caméra fixe, une caméra mobile, un son repris de la régie et une connexion Internet fiable, avec un enregistrement de la soirée.</p><p>La plateforme, le dispositif définitif et les éventuelles conditions d’accès seront précisés plus tard.</p></div></section></div>`;
  }

  function handles(path) { return ROUTES.has(path); }
  function render(host, path) {
    if (ticketQueueInterval) { clearInterval(ticketQueueInterval); ticketQueueInterval = null; }
    if (ticketCountdownInterval) { clearInterval(ticketCountdownInterval); ticketCountdownInterval = null; }
    const pages = { events: presentation, 'event-calendar': calendar, 'grand-show': grandShow, 'event-golden-card': goldenCard, 'event-golden-map': goldenMap, 'event-tickets': tickets, 'event-live': live, 'event-support': support };
    if (path === 'event-tickets' && new URLSearchParams(window.location.search).get('ticket-demo') === '1') {
      host.innerHTML = ticketsDemo();
      setupTicketDemo();
    } else {
      host.innerHTML = (pages[path] || presentation)();
      if (path === 'event-tickets') setupTicketCountdown();
      if (path === 'event-golden-map') setupGoldenMap();
    }
  }
  window.SCLEvents = { handles, render };
})();
