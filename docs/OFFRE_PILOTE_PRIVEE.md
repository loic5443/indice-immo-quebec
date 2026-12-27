# Offre annuelle pilote privée

Le tarif public reste **199 CAD/mois ou 1 999 CAD/an avant taxes**. L’exception de
999 CAD/an avant taxes est réservée aux dix destinataires des offres des
16 et 22 décembre 2026 (cinq destinataires par date). Elle n’est ni un prix public, ni un code promotionnel général.

## Quand un prospect répond

1. Vérifier l'adresse exacte de la réponse par rapport au courriel de l'offre.
2. Dans Cenlio, se connecter en tant qu'administrateur; ouvrir
   **Administration → Offre pilote annuelle privée · 999 $ CA + taxes**.
3. Saisir l'adresse exacte et confirmer qu'elle correspond à l'un des dix
   destinataires admissibles. Créer le code et le copier. Ne pas publier le code,
   ne pas le déposer dans le dépôt de code et ne l'envoyer qu'au prospect vérifié.
   Le code est stocké sous forme de hachage et n'est plus récupérable; une
   réémission invalide l'ancien code non utilisé. Une invitation non utilisée
   peut être retirée. Un code utilisé ne peut pas être réémis.
4. Le prospect crée un compte ou se connecte avec **la même adresse**, dans
   Dossiers IA → Voir les abonnements (ou Dossiers professionnels). Il ouvre
   « Vous avez reçu une invitation privée ? », saisit le code, et obtient le
   choix annuel privé 999 CAD/an. Le code ne donne pas d'accès payant et ne
   remplace pas son mot de passe. Il ne peut pas être utilisé par un autre compte.
5. Le prospect choisit lui-même son offre et accepte les conditions de
   renouvellement avant d'ouvrir Stripe. Vérifier la devise, le prix, le
   renouvellement, les taxes applicables et le lien hébergé avant de payer.
   Aucun paiement, message ni droit n'est créé par l'émission de l'invitation.
   Si un paiement public est déjà ouvert, il faut attendre son expiration ou
   faire fermer la session Stripe **non payée** par le support, puis réessayer.

Le prix annuel privé est créé dans la session Checkout normale, associé à
l'identifiant du compte, au mode Stripe et à l'ID du prix créé. Le rapprochement
de l'abonnement exige ce lien, le prix exact de 99 900 cents CAD par an (hors
taxes), le bon propriétaire et une facture professionnelle payée. Le prix
privé ne figure pas dans la table des prix publics; un compte non admissible
ne peut ni le choisir ni en faire reconnaître un abonnement. Le même
renouvellement mensuel des quotas de dossiers que l'offre annuelle publique
s'applique au pilote.

Ne pas activer la migration ni inviter des prospects en production avant la
validation du déploiement. Vérifier le paramétrage fiscal Stripe existant et
faire un test de Checkout dans un environnement de test distinct, sans
transaction réelle. Aucun changement fiscal n'est prévu dans cette branche.
