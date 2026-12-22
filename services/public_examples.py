"""Public examples and guides: no accounts, tracking or borrower data."""
from pathlib import Path
from html import escape
import json
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from services.public_seo import metadata, ORIGIN

router=APIRouter()
ASSETS=Path(__file__).resolve().parents[1]/'assets'/'campaign'
GUIDES={
 'budget':{'path':'/budget-achat-maison-quebec','title':'Jusqu’à quel prix pouvez-vous acheter au Québec?','intro':'Fixez un prix de recherche avant de choisir une maison. Le paiement hypothécaire, les taxes et les autres dépenses font partie du budget.','action':'Estimer mon budget avec mes chiffres','target':'/?budget=1',
 'body':'<h2>Le budget de la banque et votre budget de vie</h2><p>Le montant qu’un prêteur pourrait accepter et le montant avec lequel vous êtes à l’aise peuvent différer. Prévoyez aussi vos autres dépenses, votre épargne et les imprévus.</p><h2>Ce que Cenlio vous demande</h2><p>Votre revenu brut, vos dettes, votre mise de fonds, le taux et l’amortissement envisagés, puis les taxes, le chauffage, l’assurance et l’entretien. Une limite mensuelle facultative permet de fixer un plafond de logement personnel.</p><h2>L’exemple de la vidéo</h2><p>Exemple fictif : revenu annuel de 100 000 dollars, mise de fonds de 50 000 dollars, dettes de 300 dollars par mois, taux de 5 % et amortissement de 25 ans. Taxes annuelles de 4 000 dollars, chauffage de 150 dollars par mois, assurance de 100 dollars et entretien de 200 dollars par mois. Frais de condo et autres frais de logement nuls. Avec une limite logement de 2 500 dollars par mois, le moteur estime un prix de recherche d’environ 336 200 dollars, arrondi vers le bas.</p><p>Le prêt assuré standard et un taux de qualification de 7 % sont pris en compte selon les hypothèses du calcul. Les frais d’achat et la taxe sur la prime restent à prévoir séparément. Cet exemple ne représente ni votre budget ni une préapprobation. Les exceptions et revenus locatifs ne sont pas modélisés.</p>',
 'source':'<a href="https://www.canada.ca/fr/agence-consommation-matiere-financiere/services/acheter-maison.html">Préparer son budget — ACFC</a>'},
 'offres':{'path':'/comparer-offres-hypothecaires-quebec','title':'Le plus petit taux coûte-t-il vraiment moins cher?','intro':'Pour comparer deux offres, regardez le paiement, les intérêts, les frais et ce qu’il reste à rembourser sur une même durée.','action':'Voir le comparateur et son exemple gratuit','target':'/?offres=1',
 'body':'<h2>Un paiement plus bas ne dit pas tout</h2><p>Les frais et l’amortissement peuvent changer la lecture d’une offre. Comparez un même montant de prêt et une même durée pendant laquelle les deux taux sont fixes. Les conditions de remboursement et de transfert restent aussi à discuter avec votre professionnel.</p><h2>Deux offres fictives, un calcul expliqué</h2><p>Prêt de 100 000 dollars, amortissement de 25 ans et terme comparé de 12 mois. L’offre A a un taux fixe de 4 %, avec 5 000 dollars de frais comptant. L’offre B a un taux fixe de 4,5 %, sans frais. Aucune remise n’est prévue. Ce ne sont pas des taux ou offres du marché.</p><p>Les intérêts et frais modélisés sur 12 mois totalisent environ 8 924 dollars pour A et 4 413 dollars pour B. Le capital remboursé reste distinct du coût de financement. Le tableau complet affiche aussi les paiements et le solde restant.</p><h2>Utilisez vos offres écrites</h2><p>Le comparateur ne fournit pas de taux du marché et ne choisit pas un prêteur. Il ne confirme pas votre admissibilité. Les frais doivent être saisis; aucune pénalité, variation de taux, opération de remboursement anticipé ou condition non saisie n’est ajoutée automatiquement. Les calculs sont nominaux, avec paiements mensuels et capitalisation semestrielle.</p>',
 'source':'<a href="https://lautorite.qc.ca/grand-public/finances-personnelles/prets-hypothecaires/le-courtier-hypothecaire-residentiel">Comprendre le rôle du courtier — AMF</a>'},
 'valeur':{'path':'/exemples/valeur','title':'Cette maison vaut-elle son prix?','intro':'Le prix demandé, la valeur municipale et la valeur marchande sont trois repères différents.','action':'Analyser une propriété avec mes chiffres','target':'/?analyse=1',
 'body':'<h2>Trois chiffres, trois sens différents</h2><p>Le prix demandé est celui qu’affiche le vendeur. La valeur municipale est un repère fiscal. Une estimation marchande cherche à situer la propriété selon des ventes comparables et ses caractéristiques.</p><h2>Ce qu’ImmoValue peut calculer</h2><p>Vous devez fournir au moins trois ventes comparables admissibles et la superficie habitable. La qualité des renseignements et la comparabilité des biens limitent le résultat. Cenlio n’importe pas automatiquement les annonces Centris ni toutes les ventes du marché.</p><p>Sans ces données, l’estimation marchande demeure indisponible, même avec Premium. Le calcul ne tient pas lieu d’inspection et ne confirme pas l’état d’une propriété.</p><p><a href="/valeur-propriete-quebec">Lire le guide complet sur la valeur d’une propriété au Québec</a></p>',
 'source':'<a href="https://www.quebec.ca/habitation-territoire/information-fonciere/evaluation-fonciere">Évaluation foncière — Gouvernement du Québec</a>'}
}
STYLE="""<style>:root{color-scheme:light;--ink:#172033;--muted:#4b5e73;--blue:#1d4ed8}*{box-sizing:border-box}body{margin:0;background:#f4f7fb;color:var(--ink);font:18px/1.6 system-ui,sans-serif}header,main,footer{max-width:1120px;margin:auto;padding:24px}header,nav{display:flex;flex-wrap:wrap;gap:20px;align-items:center}header{justify-content:space-between}.brand{font-size:28px;font-weight:800;color:#10233f;text-decoration:none}a{color:var(--blue)}h1{font-size:clamp(30px,5vw,48px);line-height:1.15}h2{line-height:1.25}.lead{font-size:21px;max-width:740px}.btn,button{display:inline-block;padding:13px 20px;background:var(--blue);color:#fff;border:0;border-radius:10px;font:inherit;font-weight:700;text-decoration:none;cursor:pointer;min-height:48px}a:focus-visible,button:focus-visible,video:focus-visible{outline:3px solid #b45309;outline-offset:5px}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:24px}.card{background:white;border:1px solid #a6b1c2;border-radius:18px;padding:24px;margin:24px 0}.grid .card{margin:0;min-width:0}.small{font-size:16px;color:var(--muted)}video{display:block;background:#10233f;width:100%;max-height:600px;margin:18px 0;border-radius:12px}.actions{display:flex;flex-wrap:wrap;align-items:center;gap:14px;margin:22px 0}.grid h2{font-size:24px}.share-note{min-height:24px}footer{border-top:1px solid #d4dce8;margin-top:32px}@media(max-width:760px){header,main,footer{padding:18px}.grid{grid-template-columns:1fr}.card{padding:20px}video{max-height:68vh}.btn{width:100%;text-align:center}}</style>"""
def video_metadata(slug):
    item = GUIDES[slug]
    data = {'@context': 'https://schema.org', '@type': 'VideoObject',
            'name': item['title'], 'description': item['intro'],
            'thumbnailUrl': ORIGIN + f'/videos/cenlio-{slug}.png',
            'contentUrl': ORIGIN + f'/videos/cenlio-{slug}.mp4',
            'uploadDate': '2026-12-02T18:14:35-05:00',
            'inLanguage': 'fr-CA'}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace('<', '\\u003c') + '</script>'


def shell(title, path, body, description=None, video=None):
    head = metadata(title + ' | Cenlio', description or 'Budget, valeur et financement : découvrez les exemples Cenlio et essayez avec vos chiffres.', path)
    if video:
        head += video_metadata(video)
    return '<!doctype html><html lang="fr-CA"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+head+STYLE+'</head><body><header><a class="brand" href="/">Cenlio</a><nav><a href="/exemples">Les exemples</a><a href="/professionnels">Pour les professionnels</a></nav></header><main>'+body+'</main><footer><p>Cenlio — L’immobilier, plus clair.</p><nav><a href="/">Les outils Cenlio</a><a href="/budget-achat-maison-quebec">Budget d’achat</a><a href="/valeur-propriete-quebec">Valeur d’une propriété</a><a href="/comparer-offres-hypothecaires-quebec">Offres hypothécaires</a><a href="/conditions">Conditions</a><a href="/confidentialite">Confidentialité</a><a href="mailto:contactcenlio@gmail.com">contactcenlio@gmail.com</a></nav></footer></body></html>'
def clip(slug):
    return f'<video controls playsinline preload="none" poster="/videos/cenlio-{slug}.png" aria-label="Démonstration Cenlio : {slug}"><source src="/videos/cenlio-{slug}.mp4" type="video/mp4">Votre navigateur ne lit pas cette vidéo. <a href="/videos/cenlio-{slug}.mp4">Ouvrir la vidéo</a></video>'
def guide(slug):
    item=GUIDES[slug]
    body=f'<h1>{item["title"]}</h1><p class="lead">{item["intro"]}</p><p class="small">Exemple fictif • Données et limites expliquées • Aucun compte nécessaire pour regarder</p>'+clip(slug)+f'<div class="actions"><a class="btn" href="{item["target"]}">{item["action"]}</a><a href="/exemples">Voir les autres exemples</a></div><section class="card">'+item['body']+'</section><section class="card"><h2>Et pour votre propre projet?</h2><p>Créez un compte par courriel : un premier résultat personnel est offert par outil. Premium individuel, à 14,99 dollars CA par mois selon les conditions affichées avant paiement, permet de nouveaux calculs et les fonctions de dossier disponibles. Le premier résultat reste consultable avec les mêmes chiffres. ImmoValue a sa propre limite gratuite et nécessite des données admissibles.</p><p>Les calculs ne remplacent pas une évaluation professionnelle, une inspection ou une décision de prêt. Aucun paiement n’est déclenché en consultant cet exemple.</p></section><p class="small">Pour aller plus loin : '+item['source']+'</p><button type="button" id="share">Partager cet exemple</button><p class="small share-note" id="share-note" role="status"></p><script>document.getElementById("share").addEventListener("click",async()=>{try{if(navigator.share){await navigator.share({title:document.title,url:location.href});}else if(navigator.clipboard){await navigator.clipboard.writeText(location.href);document.getElementById("share-note").textContent="Lien copié. Vous pouvez le partager.";}else{document.getElementById("share-note").textContent="Copiez l’adresse de cette page pour la partager.";}}catch(e){if(e.name!=="AbortError"){document.getElementById("share-note").textContent="Copiez l’adresse de cette page pour la partager.";}}});</script>'
    return shell(item['title'],item['path'],body,description=item['intro'],video=slug)
@router.get('/exemples',response_class=HTMLResponse)
def examples():
    body='<h1>Une question. Un exemple. Vos prochains chiffres.</h1><p class="lead">Découvrez Cenlio en trois courtes vidéos. Les chiffres sont fictifs et les limites restent visibles.</p><div class="grid">'
    for slug,item in GUIDES.items():
        body+=f'<article class="card"><h2>{item["title"]}</h2><p>{item["intro"]}</p>'+clip(slug)+f'<a class="btn" href="{item["path"]}">Comprendre cet exemple</a><p><a href="{item["target"]}">{item["action"]}</a></p></article>'
    body+='</div><section class="card"><h2>Commencez avec vos chiffres</h2><p>Un premier résultat est offert par outil avec un compte. Premium permet ensuite de tester de nouveaux chiffres et de garder les dossiers disponibles. Les hypothèses et les limites sont présentées dans les outils.</p><a class="btn" href="/">Choisir mon outil</a></section>'
    return shell('Découvrez Cenlio en exemples','/exemples',body)
@router.get('/budget-achat-maison-quebec',response_class=HTMLResponse)
def budget_guide(): return guide('budget')
@router.get('/comparer-offres-hypothecaires-quebec',response_class=HTMLResponse)
def offers_guide(): return guide('offres')


@router.get('/exemples/valeur', response_class=HTMLResponse)
def value_video_guide(): return guide('valeur')


@router.get('/professionnels', response_class=HTMLResponse)
def professional_guide():
    body = """<p class="small">Cenlio pour les courtiers hypothécaires et les professionnels de l’immobilier au Québec</p>
<h1>Déposez les documents. Vérifiez les chiffres. Préparez le dossier client.</h1>
<p class="lead">Cenlio repère les chiffres lisibles dans vos documents et indique leur source. Choisissez les valeurs à reprendre, complétez les renseignements manquants, puis préparez le calendrier d’argent, les scénarios et le rapport client PDF.</p>
<div class="actions"><a class="btn" href="/?pros=1">Voir le dossier exemple sans compte</a><a href="mailto:contactcenlio@gmail.com?subject=Demonstration%20professionnelle">Organiser une démonstration</a></div>
<div class="grid"><section class="card"><h2>Que reste-t-il après la vente?</h2><p>Prix saisi moins le remboursement hypothécaire, les frais et la pénalité. Chaque chiffre indique sa source et son statut : confirmé par vous, estimé ou manquant.</p></section>
<section class="card"><h2>Quand l’argent risque-t-il de manquer?</h2><p>Le calendrier compare l’argent disponible avec les sorties à prévoir. Testez une vente retardée de 30, 60 ou 90 jours ou un prix de vente inférieur de 10 %.</p></section>
<section class="card"><h2>Que remettre au client?</h2><p>Un rapport PDF avec les chiffres, les scénarios, les sources et les confirmations à obtenir du prêteur et du notaire. Mettez le dossier à jour lorsque le projet évolue.</p></section></div>
<section class="card"><h2>Cenlio Professionnel — 199 $ CA/mois ou 1 999 $ CA/an</h2><p>Un utilisateur. Cinq nouveaux dossiers par période mensuelle de facturation. Les places inutilisées ne sont pas reportées. Les mises à jour des dossiers existants et leurs rapports sont inclus pendant l’abonnement actif. Aucun frais de dépassement automatique.</p><p>Taxes applicables en sus. Renouvellement automatique chaque mois. Annulation du renouvellement dans votre espace de facturation. Après la période payée, vos dossiers restent consultables, téléchargeables et supprimables.</p><a class="btn" href="/?pros=1">Voir l’exemple et l’offre professionnelle</a></section>
<section class="card"><h2>Combien de temps pouvez-vous gagner?</h2><p>Le but : éviter de retaper les renseignements reconnus et reprendre les scénarios sans reconstruire votre calcul. Indiquez votre durée habituelle de préparation et comparez-la à votre durée mesurée dans Cenlio. Le temps de lecture est affiché séparément du dépôt et de votre vérification. Aucun dossier complet en 30 secondes ni nombre d’heures économisées n’est garanti : il faut le mesurer avec vos documents réels.</p></section>
<section class="card"><h2>Équipes — sur devis</h2><p>Plusieurs utilisateurs ou davantage de dossiers? Décrivez votre besoin à Cenlio. Aucun engagement ni paiement automatique par courriel.</p><a href="mailto:contactcenlio@gmail.com?subject=Offre%20equipe%20Cenlio">Demander une proposition</a></section>
<section class="card"><h2>Un outil pour préparer la rencontre</h2><p>La lecture locale accepte les PDF, les images PNG/JPG, les documents Word DOCX et les textes UTF-8, dans les limites indiquées dans le produit. Certains champs, mises en page et écritures ne sont pas reconnus. Les documents ne sont pas envoyés à un fournisseur d’IA. Les propositions doivent être vérifiées par le professionnel. Pas de préapprobation, d’estimation marchande automatique ni d’accès client partagé en ligne. Le PDF peut être remis aux personnes autorisées. Le calendrier et ses limites sont expliqués dans le dossier.</p><p>Les outils pour particuliers et Premium individuel restent distincts. Une démonstration fictive est accessible sans compte ni paiement.</p></section>"""
    return shell('Cenlio Professionnel — dossiers vendre pour acheter à 199 $ CA/mois ou 1 999 $ CA/an', '/professionnels', body,
                 description='Préparez vos dossiers de vente et achat : calendrier des fonds, scénarios de retard, budget et rapport client PDF. Cenlio Professionnel : 199 $ CA/mois ou 1 999 $ CA/an, 5 nouveaux dossiers.')


@router.get('/videos/{filename}')
def video_asset(filename:str):
    allowed={f'cenlio-{slug}.{ext}' for slug in GUIDES for ext in ('mp4','png')}
    allowed.update({'cenlio-chrono.mp4','cenlio-dossiers-2027.mp4'})
    if filename not in allowed or not (ASSETS/filename).is_file():
        raise HTTPException(status_code=404)
    return FileResponse(ASSETS/filename,media_type='video/mp4' if filename.endswith('.mp4') else 'image/png',headers={'Cache-Control':'public, max-age=86400'})
