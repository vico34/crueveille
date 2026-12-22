# CrueVeille pour Home Assistant

![CrueVeille](custom_components/vigicrues_alert/brand/icon.png)

**Description courte:** integration Home Assistant de surveillance Vigicrues/Hub'Eau pour anticiper les crues locales et declencher des alertes inondation selon une position, une station hydrometrique et des seuils configures.

Integration personnalisee Home Assistant qui surveille une station hydrometrique Vigicrues/Hub'Eau proche d'une position et genere une alerte locale de risque d'inondation.

Elle utilise l'API Hydrometrie Hub'Eau, dont les mesures temps reel proviennent de la plateforme HYDRO Centrale operee par le Service Central Vigicrues. Les hauteurs sont publiees en millimetres et les debits en litres par seconde par l'API; l'integration les convertit en metres et m3/s.

## Fonctionnalites

- Recherche automatique de la station la plus proche d'une latitude/longitude dans un rayon configurable.
- Possibilite de forcer un code station Vigicrues.
- Capteurs Home Assistant:
  - hauteur d'eau;
  - debit;
  - vitesse de montee en cm/h;
  - hauteur projetee sur quelques heures;
  - niveau de risque local;
  - distance de la station.
- Capteur binaire `Alerte inondation` active quand le niveau de risque atteint le seuil choisi.

## Installation manuelle

1. Copier le dossier `custom_components/vigicrues_alert` dans le dossier `custom_components` de Home Assistant.
2. Redemarrer Home Assistant.
3. Aller dans `Parametres > Appareils et services > Ajouter une integration`.
4. Chercher `Vigicrues Alert`.

## Installation avec HACS

Le depot est compatible avec une installation HACS comme depot personnalise:

1. Ouvrir HACS dans Home Assistant.
2. Aller dans `Integrations`.
3. Ouvrir le menu puis `Depots personnalises`.
4. Ajouter `https://github.com/vico34/crueveille`.
5. Choisir la categorie `Integration`.
6. Installer `CrueVeille`, puis redemarrer Home Assistant.

Lien direct:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vico34&repository=crueveille&category=integration)

Pour une inclusion dans les depots HACS par defaut, le depot doit rester public, avoir une description, des topics, les GitHub Actions HACS/Hassfest au vert, puis une release GitHub complete avant la demande d'ajout dans `hacs/default`.

## Soutenir le projet

Si CrueVeille vous est utile, vous pouvez soutenir le developpement:

[Buy Me a Coffee](https://buymeacoffee.com/vicar)

## Configuration

Vous pouvez configurer l'integration de deux facons:

- par position: latitude, longitude et rayon de recherche;
- par code station: le code exact d'une station hydrometrique Vigicrues.

Les seuils de hauteur sont optionnels, car ils dependent du repere local de chaque station. Pour une alerte fiable, renseignez au minimum:

- `Seuil hauteur vigilance (m)`;
- `Seuil hauteur critique (m)`;
- `Hausse vigilance (cm/h)`;
- `Hausse critique (cm/h)`.

Sans seuil de hauteur, l'integration alerte uniquement sur la vitesse de montee et la tendance projetee.

## Préalerte du bassin

Dans les options de CrueVeille, renseignez jusqu’à six codes de stations Hub’Eau séparés par des virgules. Sélectionnez les stations sur le cours d’eau ou ses affluents en amont de votre point de suivi. CrueVeille vérifie leur existence. Le lien hydraulique et les temps de propagation restent à confirmer localement.

- **Précipitations prévues** affiche le cumul en mm aux coordonnées de la station locale. Open-Meteo reçoit ces coordonnées publiques lorsque la météo est activée (par défaut). Les intervalles horaires commencent au début de l’heure en cours et couvrent la durée de projection configurée (3 h par défaut).
- **Probabilité horaire maximale** indique la plus forte probabilité sur une heure de cette fenêtre. Le signal pluie exige à la fois un cumul et un maximum horaire suffisants.
- **Montée maximale en amont** expose le maximum des tendances en cm/h. L’attribut `stations` détaille chaque hauteur, date et tendance. Chaque calcul exige au moins 30 minutes de recul dans les deux dernières heures. Les hauteurs dépendent du repère de chaque station.
- **Préalerte du bassin** expose les états `rain`, `upstream` ou `combined` pour les automatisations. Un signal disponible reste visible même si une autre source manque. En l’absence de dépassement, `incomplete` signale une couverture partielle et `clear` indique que les sources actives sont disponibles et aucun seuil de préalerte n’est atteint. Sans source activée, l’état est inconnu.

Les réglages initiaux (10 mm, 70 %, 10 cm/h en amont) sont des exemples à ajuster au bassin. La préalerte est indépendante du capteur binaire local. La projection de hauteur conserve la pente locale, sans conversion des pluies en hauteur d’eau. Les données sont interrogées toutes les 15 minutes.

Prévisions fournies par [Open-Meteo](https://open-meteo.com/) sous [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Limites importantes

Cette integration ne remplace pas les bulletins officiels Vigicrues, les consignes prefectorales, les alertes FR-Alert ou les dispositifs communaux. Elle produit un signal domotique local a partir des mesures disponibles et de seuils que vous configurez.

L'API Hub'Eau Hydrometrie expose des mesures quasi temps reel et non une prevision officielle de zone inondee. La "hauteur projetee" est une extrapolation simple de tendance recente.

Sources:

- API Hydrometrie Hub'Eau: https://hubeau.eaufrance.fr/page/api-hydrometrie
- Vigicrues: https://www.vigicrues.gouv.fr/

## Réseau et vigilance (0.3.0)

Le capteur **Vigilance officielle Vigicrues** affiche la couleur du tronçon lorsque la station est explicitement répertoriée sur un des trois tronçons proches examinés. Une valeur inconnue peut indiquer une absence de couverture ou un service indisponible. Consultez le [bulletin Vigicrues](https://www.vigicrues.gouv.fr/) pour les consignes et les horaires. Sources utilisées [carte GeoJSON](https://www.vigicrues.gouv.fr/services/InfoVigiCru.geojson) et [référentiel des tronçons](https://www.vigicrues.gouv.fr/services/TronEntVigiCru.json).

Dans **Stations amont possibles**, ouvrez l’attribut `candidates`. La recherche locale filtre les stations actives du même cours d’eau avec un repère plus élevé dans le même système altimétrique. Le champ `same_reach` indique si le rattachement au même tronçon a été retrouvé. Vérifiez le sens d’écoulement et les ouvrages sur la carte avant de copier les codes dans les options. Cette méthode peut manquer les affluents ou suggérer un mauvais emplacement.

Chaque capteur **Amont** expose le décalage `peak_delay_min` entre les deux maxima des six dernières heures. Le calcul demande deux pics distincts, chacun entouré de deux observations de chaque côté, une amplitude de 5 cm de part et d’autre et des intervalles de 45 minutes au plus. Une valeur vide indique que la chronologie ou les données sont insuffisantes. Deux pics peuvent avoir des causes différentes. Ce décalage observé ne prédit pas l’heure de la prochaine crue.

Le **Contexte humide** combine les précipitations modélisées des 24 dernières heures et l’humidité volumique des premiers 0 à 1 cm de sol à la station locale. Les seuils de départ (20 mm et 35 %) sont ajustables. Pour obtenir une saturation superficielle indicative, renseignez la porosité locale en pourcentage. Le calcul divise l’humidité volumique par la porosité et plafonne à 100 %. Sans porosité la saturation reste inconnue. Ce contexte et la vigilance officielle sont des indicateurs indépendants des seuils d’alerte locaux.

## Carte interactive

Après redémarrage, ajoutez la ressource JavaScript de type module `/crueveille/map.js` dans les ressources du tableau de bord Home Assistant. Ajoutez une carte manuelle avec l’identifiant réel de votre capteur de hauteur locale.

```yaml
type: custom:crueveille-map
title: Suivi du bassin
entity: sensor.ma_station_hauteur_d_eau
```

La carte utilise le composant cartographique de Home Assistant. Elle retrouve les capteurs amont géolocalisés du même appareil. Touchez une ligne pour consulter le détail et l’historique.
