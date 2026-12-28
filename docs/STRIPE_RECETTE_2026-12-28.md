# Stripe — recette du 28 décembre 2026

**Bac à sable uniquement.** Aucune commande réelle, collecte réelle, modification du compte Stripe live, de ses tarifs, de ses réglages fiscaux ou de Render. Les montants ci-dessous sont fictifs et ne valident pas le statut fiscal de Cenlio.

## Résultats observés dans le vrai sandbox Stripe

Le sandbox existant a été vérifié (`livemode=false`, mention « Bac à sable »), via le Shell Stripe officiel du tableau de bord authentifié. Les réglages de simulation existants n'ont pas été modifiés : siège de simulation QC, comportement hors taxes, deux inscriptions de test fédérale/provinciale actives, pas de catégorie fiscale par défaut.

- Checkout mensuel professionnel à 199 CAD, paramètres reproduits depuis le code, sans catégorie fiscale, taxes automatiques activées : **refus** `all_line_items_missing_product_tax_code`.
- Même Checkout sans calcul automatique : session créée 199,00 CAD, non payée ; puis expirée, aucun abonnement.
- Même Checkout avec calcul automatique et catégorie de simulation déjà approuvée en octobre (logiciel SaaS usage personnel, choisie uniquement pour l'essai) : ouverture en français canadien, saisie d'une carte officielle de test et d'une adresse fictive QC, paiement **réussi**. Prix 199,00 CAD, TPS 9,95 CAD, TVQ 19,85 CAD, total fictif 228,80 CAD ; facture payée, `automatic_tax.status=complete`, deux taxes `standard_rated`.
- Abonnement fictif actif, puis résiliation programmée (`cancel_at_period_end=true`, reste actif), enfin résiliation effective vérifiée (`status=canceled`). Aucun renouvellement futur de cet abonnement de recette. Stripe a généré les événements `checkout.session.completed` et `customer.subscription.deleted` correspondant exactement à la session et à l'abonnement du test.

La création de ces sessions a été exécutée au Shell Stripe sans clé exposée, à partir des paramètres du service. L'URL de retour a été remplacée par un domaine de test non résolu afin d'empêcher toute modification de Cenlio production ; ce n'est pas un essai de retour navigateur ou de livraison automatique du webhook de production. Les tests locaux valident séparément les droits et les signatures.

## Correction locale, à ne pas activer sans décision fiscale

Le code peut désormais recevoir `CENLIO_STRIPE_PROFESSIONAL_TAX_CODE` (option d'environnement serveur). Quand `IMMORADAR_STRIPE_AUTOMATIC_TAX_ENABLED=1`, les tarifs professionnels mensuel, annuel et pilote exigent un identifiant de catégorie fiscal explicitement configuré (format Stripe `txcd_` suivi de huit chiffres) avant tout appel de création Stripe. Ils le transmettent à `line_items[0][price_data][product_data][tax_code]`, sans modifier les prix hors taxes ni le parcours individuel. Si les taxes automatiques sont désactivées, aucun code produit n'est ajouté et aucun changement de prix n'est fait.

Un identifiant bien formé n'est pas une validation juridique de sa catégorie, ni une preuve des inscriptions. Stripe identifie comme candidat « Software as a service (SaaS) - business use » (`txcd_10103001`) pour un logiciel en ligne non téléchargeable destiné aux entreprises ; l'usage personnel (`txcd_10103000`) est une autre catégorie. La distinction n'est pertinente que pour les ventes américaines selon le catalogue Stripe. Ne pas confondre l'ancienne catégorie de simulation et la qualification commerciale. La catégorie et les inscriptions réelles doivent être confirmées avant tout changement de configuration live.

Références : [Stripe Tax et catégories](https://docs.stripe.com/tax/tax-codes), [Stripe Tax et inscriptions](https://docs.stripe.com/tax/registering), [calcul des taxes Checkout](https://docs.stripe.com/payments/checkout/taxes).
