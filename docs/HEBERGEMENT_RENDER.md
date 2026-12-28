# Cenlio — hébergement persistant sans domaine personnalisé

## Préparation Cenlio du 23 octobre 2026

Le Blueprint cible explicitement le dépôt `loic5443/indice-immo-quebec` et la branche `codex/hosting-persistent-cenlio-2026-10-23`, à partir du code Cenlio `f564e093`. Le service et le disque proposés se nomment `cenlio` et `cenlio-data`. Les identifiants techniques de la base restent compatibles avec les données existantes.

Tarifs publics Render revérifiés le 23 octobre : serveur `0.5c-512mb` à **7 USD/mois**, disque de 1 Go à **0,25 USD/mois**, soit **7,25 USD/mois de base**. Taxes, conversion et dépassements éventuels en supplément. Ce montant n'est pas un plafond de facturation. Le récapitulatif du compte doit être vérifié avant création. Aucune ressource payante n'est créée par cette préparation.

Le disque conserve les comptes après redémarrage; les paiements et courriels restent désactivés. Le workflow « Hébergement persistant » doit réussir sur cette branche avant activation. La recette sur le vrai service et une sauvegarde externe restent nécessaires après activation.

## Proposition préparée le 16 octobre 2026

La branche part de `codex/launch-october-2026`, commit `0c16d53`. Aucun compte Render, abonnement payant, paiement Stripe ou envoi réel de courriel n’est créé par les fichiers de configuration.

Streamlit Community Cloud est déjà lié au projet, mais ne garantit pas la conservation des fichiers locaux. La base SQLite des comptes, dossiers et abonnements exige un stockage persistant avant l’ouverture commerciale.

## Déploiement proposé

- Un seul service Docker Render, une seule instance, avec un disque de 1 Go monté sur `/app/var`.
- Plan proposé : `0.5c-512mb`, région `virginia` (États-Unis). La localisation des données devra être retenue explicitement pour l’ouverture du service.
- Tarif affiché le 16 octobre : serveur 7 USD/mois et disque 0,25 USD/Go/mois, soit 7,25 USD/mois de base. Taxes, conversion de devise, dépassements réseau et éventuels autres services sont en supplément. Revoir le montant affiché dans le compte avant toute création payante.
- L’espace de travail Hobby n’a pas de frais fixes; le calcul et le disque restent payants. Aucun espace Pro n’est requis par cette configuration.
- URL `https://…onrender.com` et certificat TLS fournis par Render; aucun domaine personnalisé n’est nécessaire.
- Caddy expose le port public `PORT`; Streamlit et FastAPI restent sur les ports internes de la même instance. Ils utilisent exactement le même fichier SQLite.
- Les migrations sont lancées au démarrage, après montage du disque, jamais à la construction de l’image ou dans un job séparé.
- Le lanceur prépare les permissions du répertoire puis abandonne les privilèges root avant les migrations et les serveurs.
- Une panne d’un processus essentiel arrête tous les autres et fait échouer l’instance. L’endpoint `/_deployment/ready` vérifie la base et la disponibilité de Streamlit.
- Le proxy ne consigne pas les URI ni les en-têtes dans ses erreurs, pour éviter de copier des liens de récupération ou des cookies dans les journaux.

## Procédure quand les accès et le coût seront approuvés

1. Lier le dépôt et la branche validée au compte Render, puis importer `render.yaml` comme Blueprint. Ne pas cliquer sur la création des ressources payantes avant revue du récapitulatif.
2. Vérifier le plan, la région, le disque et le Dockerfile `deployment/render.Dockerfile`. Le plan Free ne permet pas ce disque persistant.
3. Vérifier la réussite du workflow GitHub « Hébergement persistant ». Il construit l’image, valide Caddy, ouvre une vraie session Streamlit, crée un compte fictif puis recrée le conteneur sur le même volume pour vérifier la conservation du compte.
4. Créer le service après accord sur les frais. Les paiements, courriels et opérations périodiques restent désactivés.
5. Vérifier la santé, les journaux et la page d’accueil, puis lancer `python -m scripts.check_hosted_runtime --url https://<url-du-service>` depuis le conteneur ou un poste possédant les dépendances du projet.
6. Créer un compte de recette et un dossier fictif, redémarrer le service depuis Render et confirmer qu’ils sont encore disponibles. Contrôler les ressources mémoire et les temps de réponse avant d’ouvrir les inscriptions.
7. Préparer une sauvegarde SQLite cohérente et sa copie hors du serveur; tester une restauration avant d’accueillir des données réelles. Les sauvegardes sur le même disque ne remplacent pas cette copie externe.

Le lanceur reprend `RENDER_EXTERNAL_URL` pour `IMMORADAR_PUBLIC_URL` si aucune URL explicite n’a été configurée. Une URL fournie manuellement doit être une origine HTTPS sans identifiants, chemin ou paramètres.

## Limites de validation

- 404 tests Python réussis; configuration Caddy 2.10.2 validée avec son binaire réel.
- Trois services exécutés ensemble dans l’environnement de préparation : vérification HTTP, session Streamlit via WebSocket, sauvegarde d’un compte et d’un dossier fictifs, arrêt puis redémarrage avec données conservées.
- Docker n’est pas disponible dans cet environnement. La construction de l’image, les permissions réelles du volume Docker et le fonctionnement dans la limite de 512 Mo doivent passer dans le workflow GitHub et sur Render. Les tests de processus ne remplacent pas cette validation.
- Ce plan mémoire est une proposition de lancement limité, pas une capacité de trafic garantie. Aucune charge simultanée ni montée en charge n’a été validée.
- Une seule instance est compatible avec ce stockage. Les déploiements avec disque impliquent une interruption brève; plusieurs répliques nécessiteraient une base partagée adaptée.
- Le site Streamlit existant n’est ni supprimé ni modifié par cette configuration. Aucune base existante n’est importée automatiquement.
- La facturation réelle, les courriels, la politique de confidentialité et les conditions commerciales restent à valider avant l’ouverture payante.

## Sources officielles

- https://docs.streamlit.io/develop/concepts/connections/connecting-to-data
- https://render.com/docs/disks
- https://render.com/docs/blueprint-spec
- https://render.com/docs/environment-variables
- https://render.com/docs/web-services
- https://render.com/pricing

## Suivi interne de Cenlio, sans nouveau service

Le rapport existant `Cenlio usage report:` est émis au démarrage puis toutes les heures
dans les journaux **privés** du service Render. Il utilise une transaction SQLite en lecture
seule; aucune donnée brute (adresse courriel, adresse IP, identifiant de session, données
ou texte de dossier) ne se trouve dans le rapport, et aucun endpoint public n'est ajouté.
Les statistiques existantes restent facultatives, désactivées par défaut, et limitées aux
sessions de l'application dont le visiteur a accepté la mesure. Elles ne représentent
donc ni toutes les visites du site, ni des personnes uniques, ni les requêtes HTTP.
Les pages publiques statiques, robots et préchargements ne sont pas assimilés à des visites
de l'application. Aucune nouvelle balise de suivi ou ressource payante.

Pour le bilan, lire le dernier événement avec le filtre texte `Cenlio usage report:`
dans les journaux du service, vérifier sa date `as_of_utc`, puis sélectionner la veille
UTC complète dans `daily_sessions` (`event=visit`). Ne pas additionner les instantanés de
la journée. Si le rapport a plus de deux heures, indiquer que les chiffres ne sont plus
à jour. Une journée sans ligne signifie zéro session volontaire *observée*, jamais
zéro visiteur. Le rapport utilise des jours UTC, et le jour courant est partiel.
Un même identifiant de session peut être présent deux jours différents; pour une période
de 7, 30 ou 90 jours, les totaux distincts figurent dans `sessions`.

Les étapes anonymes sont des catégories fixes (espace IA, clic essai, création de compte,
demande et réussite de préparation IA, enregistrement, passage à Stripe). Consentement
explicite requis. Une session peut sauter une étape : `consented_stage_sessions` présente
des nombres de sessions distinctes par événement, pas un taux causal ni une attribution de vente.
La révocation efface les mesures de la session active; le compteur actif expire les
dates de plus de 90 jours. Les copies de sauvegarde restent soumises à leur rétention
distincte et ne doivent pas être utilisées pour reconstruire les sessions retirées.
Aucun identifiant de compte, de document, URL, adresse IP ni empreinte n'est stocké dans
ce compteur. Aucun filtre de robots ni compteur de personnes distinctes n'est revendiqué.

Le rapport contient aussi des compteurs agrégés pour les comptes non administrateurs
récemment créés et les dossiers IA réellement enregistrés, ainsi que les brouillons
préparés. Ce sont des enregistrements encore présents dans la base; des comptes/dossiers
de test peuvent y figurer. Un brouillon préparé n'est pas nécessairement enregistré
ni facturé. La facturation réelle reste à confirmer dans Stripe, pas dans ces compteurs.
Les compteurs historiques restent bruts. `non_test_business_activity` exclut les
administrateurs et les comptes de test explicitement listés par l'opérateur dans
`CENLIO_METRICS_TEST_EMAILS` (adresses exactes séparées par virgule; ne jamais les
inscrire dans le dépôt ni les journaux). Vérifier le champ
`known_test_exclusion_configured` avant d'interpréter ces nombres; les tests non
identifiés peuvent toujours y figurer, et les visites de test anonymes précédentes
sont non distinguables. Un compte admin/test connecté retire aussi les événements
de sa session active. Le décompte des ventes et des revenus réels relève de Stripe,
pas des clics Stripe ni des abonnements. Aucune modification au tarif ou à la
logique du parcours de paiement.

### Archivage des copies SQLite planifiées

Quand la sauvegarde planifiée est activée, le travailleur archive sans perte les
copies reconnues les plus anciennes, avant puis après une nouvelle sauvegarde.
Les sept copies planifiées brutes les plus récentes restent intactes. Une copie
plus ancienne doit passer les contrôles SQLite stricts, puis son SHA-256 doit
correspondre aux octets décompressés du gzip avant et après publication exclusive
et durable. L'original n'est retiré qu'après ces vérifications et un dernier
contrôle d'identité et de SHA-256. Une copie inconnue, un lien symbolique, une
copie avec fichiers SQLite annexes, une archive préexistante, un changement de
source, un manque d'espace ou un échec de validation ne sont jamais écrasés.

Les archives gzip ne sont jamais expirées ni supprimées automatiquement. Les
copies de prévol et les fichiers temporaires ne font pas partie de cet archivage.
Une réserve conservatrice empêche la compression de saturer le disque à son tour.
Les journaux donnent uniquement des compteurs de tentatives et un diagnostic
`backup_storage` (`ok`, `low_space`, `space_unknown`); un espace résiduel
inférieur à la plus grande des deux valeurs (deux tailles de la base, ou une
taille de base plus 64 Mio) déclenche `low_space` et interdit une nouvelle copie
qui risquerait de saturer le disque.
Même compressées, les archives grandissent avec le temps. Prévoir une revue
de capacité sans effacer ni agrandir le disque automatiquement.
