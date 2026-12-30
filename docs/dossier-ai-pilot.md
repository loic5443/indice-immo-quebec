# Dossiers IA : pilote limité

## Alternative gratuite Groq

Branchement développé pour le compte Groq Free, sans carte ni passage au plan Developer. Le fournisseur ne peut pas être activé sans compte et clé privée appartenant à Cenlio. Configuration secrète Render : `GROQ_API_KEY`, `CENLIO_DOCUMENT_AI_PROVIDER=groq`, `CENLIO_DOCUMENT_AI_MODEL=openai/gpt-oss-20b`, puis `CENLIO_GROQ_FREE_PLAN_CONFIRMED=1` uniquement après vérification que l'organisation est sur Free sans moyen de paiement, et `CENLIO_DOCUMENT_AI_ENABLED=1`. Ne jamais coller la clé dans une conversation ou un dépôt. Le modèle et la prise en charge du schéma strict ont été vérifiés dans la documentation Groq le 12 décembre 2026.

La confirmation de configuration n'est pas une vérification bancaire automatique : une clé API ne prouve pas le plan du compte. Rester sur Free; désactiver Cenlio avant toute modification du plan. Au quota atteint (HTTP 429), afficher une erreur, sans relance automatique ni fournisseur payant de secours. Les trois essais par compte et dix au total par jour restent en place. Ne pas promettre un nombre de dossiers gratuit illimité ni une durée de quota permanente.

Le consentement identifie Groq, est renouvelé si le fournisseur ou modèle change et figure dans le compteur. Seule la clé du fournisseur sélectionné atteint son processus IA; les processus de lecture ne reçoivent aucune clé. Les valeurs et citations sont vérifiées par le même contrôle de présence textuelle. Avant toute ouverture aux documents réels : compléter l'évaluation des facteurs relatifs à la vie privée et les contrôles fournisseur. Premier essai sur les ensembles fictifs seulement. Les tests simulés ne remplacent pas un appel réel.

Sources : https://console.groq.com/docs/billing-faqs ; https://console.groq.com/docs/rate-limits ; https://console.groq.com/docs/structured-outputs ; https://console.groq.com/docs/your-data.

Trois profils : préparation de rénovation, justificatifs de dépenses et fiche fournisseur. Un PDF de travail avec extraits et sources; aucun formulaire officiel, décision réglementaire, validation d'identité ou admissibilité fiscale. Les renseignements absents restent absents. Les divergences sont proposées à la sélection explicite. Les saisies manuelles ne reçoivent jamais de fausse source.

## Activation

Le pilote reste désactivé par défaut. Créer un projet API OpenAI avec un budget d'utilisation adapté (l'abonnement ChatGPT ne couvre pas l'API). Configurer la clé uniquement dans les variables secrètes Render, jamais dans Git ni dans une conversation. Choisir un modèle actuellement disponible qui accepte les Structured Outputs de l'API Responses, puis configurer `CENLIO_DOCUMENT_AI_MODEL`, `OPENAI_API_KEY`, `CENLIO_DOCUMENT_AI_ENABLED=1`. Autoriser les identifiants des comptes pilotes dans `CENLIO_DOCUMENT_AI_PILOT_USERS` (administrateurs déjà autorisés). Aucun abonnement payant n'est créé ou modifié.

Tester d'abord trois documents fictifs et contrôler les champs, citations, contradictions et PDF avant d'inviter des clients. Faire l'évaluation des facteurs relatifs à la vie privée pour ce traitement avant de recueillir des dossiers réels; cette note n'est pas une évaluation complétée ni une conclusion de conformité. Vérifier le contrat du fournisseur et les règles de conservation/région appropriées aux renseignements traités.

## Limites et délais

Dépôt progressif de fichiers PDF/DOCX/TXT/PNG/JPG (chaque document doit contribuer au moins un passage lisible), 4 Mo par fichier et 8 Mo par lot; maximum 24 000 caractères / 60 passages. Lecture locale bornée à 9 secondes au total; appel IA au maximum 18 secondes; processus complet interrompu après 28 secondes. Le PDF de brouillon fait partie du traitement. Le dépôt réseau, l'attente de l'interface et la vérification humaine sont exclus du chronomètre. Ce budget de temps ne garantit pas une préparation réussie : un document difficile, un fournisseur lent ou un refus produit une erreur explicite. Aucune relance payante automatique.

Trois tentatives par utilisateur et dix globalement par jour UTC, échecs inclus, réservation transactionnelle. Une préparation simultanée par processus. Ces plafonds limitent les appels, pas un montant monétaire garanti : configurer également les contrôles de coût du fournisseur. Aucun débit API réel ni test de latence réelle ne doit être annoncé avant activation et mesure.

## Données

Seul le texte extrait, les noms de fichiers et leurs passages sont transmis à l'API OpenAI après consentement explicite. `store=false`, aucun outil externe, URL fixe, aucune redirection, pas de données de compte ou de clés dans l'entrée. Les documents peuvent contenir des instructions malveillantes : l'extraction est bornée par un schéma et les valeurs doivent être présentes dans les citations sources. Cette vérification confirme une présence textuelle, pas la véracité du document ni la justesse du classement.

Fichiers temporaires supprimés à la fin; résultats conservés seulement en session et dans les téléchargements utilisateur. Le bouton d'effacement vide les fichiers/résultats de la session; un téléchargement externe reste sous la responsabilité de l'utilisateur. La table `document_ai_attempts` conserve uniquement l'identifiant du compte, le profil, la date, le statut, la durée et la version de consentement; export par compte et suppression en cascade. OpenAI peut conserver des journaux de sécurité jusqu'à 30 jours par défaut : `store=false` n'est pas une rétention zéro. Ne pas recueillir de données médicales, NAS, pièces d'identité ou informations bancaires via ce pilote.

Références fournisseur : https://developers.openai.com/api/docs/guides/structured-outputs et https://developers.openai.com/api/docs/guides/your-data.

## Exemples représentatifs et budget nul

Le 12 décembre, l'utilisateur a confirmé : aucune dépense pour le moment. Ne pas activer une API payante. Les trois ensembles fictifs sont téléchargeables sans compte depuis le pilote et accessibles depuis l'accueil : neuf documents, treize pages PDF plus une image JPEG. Ils reproduisent des formats de clients, pas des dossiers clients authentiques. Les points de référence sont écrits à la main et ne sont jamais présentés comme des sorties IA.

`python -m scripts.evaluate_document_examples --output <dossier>` mesure la lecture locale uniquement, sans clé ni appel API. En construction Docker Linux, `python -m scripts.verify_document_examples` exerce le même lecteur avec les PDF multipages et la photo, exige la présence des montants/références de contrôle et échoue si l'OCR n'a pas fonctionné. Le rapport embarqué porte uniquement sur cet environnement de construction; aucune qualité ou latence IA réelle n'en est déduite.

Limite fonctionnelle constatée : le profil dépenses ne produit pas encore un registre consolidé de factures. La sélection par champ exige de traiter les factures séparément pour un résultat final distinct. Ne pas promettre une comptabilité automatisée multi-factures.
