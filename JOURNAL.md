# Journal

Format : 3 lignes par étape (fait, bloqué, chiffres mesurés).

## Étape 0 — Repo et environnement (2026-10-20)
- **Fait** : venv uv Python 3.13 ; torch CPU (`cuda.is_available() = False`) ; e5 chargé avec préfixes ; Neon via asyncpg depuis Windows : `CREATE EXTENSION vector` OK, TLS obligatoire vérifié ; Gemini `gemini-3.5-flash-lite` → réponse Pydantic valide (`json_schema`, `thinking_level=minimal`) ; dépendances figées (wheels Windows cp313 vérifiées) ; tests verts.
- **Bloqué** : quota AI Studio à relever.
- **Chiffres** : Python 3.13.16 ; uv 0.13.3 (Windows) / 0.11.32 (Linux) ; torch 2.14.1+cpu ; 94 paquets runtime / 98 dev (132 au total) ; e5 : dim 384, cosinus 0,9066 (passage pertinent) vs 0,7730 (hors sujet) ; Neon : PostgreSQL 18.6 + pgvector 0.8.6 ; base locale/CI : PostgreSQL 17.10 + pgvector 0.8.2 ; `check_env all` en 42 s (Linux, modèle en cache) ; 8 tests passés.

## Étape 1 — Livre → pages (2026-10-20)
- **Fait** : PDF officiel téléchargé ; `pages.jsonl` des chapitres 6-7 (numéros de page PDF, section, texte nettoyé) ; 0 pied de page restant ; chapitre 7 relu par échantillon (4 pages comparées au rendu du PDF : prose et tableaux fidèles) + contrôles automatiques sur toutes les pages.
- **Bloqué** : rien. Limite : formules perdues (dessinées dans le PDF).
- **Chiffres** : PDF 569 pages, 37,3 Mo ; chapitre 6 = 66 pages, 129 116 caractères ; chapitre 7 = 45 pages non vides (1 page blanche écartée), 116 340 caractères ; total 111 pages, 245 456 caractères ; 39/111 pages avec ≥ 3 traces de formule perdue ; ingestion en 3 s ; 22 tests passés.

## Étape 2 — Catalogue de notions (2026-10-20)
- **Fait** : schéma Pydantic du catalogue ; brouillon par `gemini-3.5-flash-lite` (1 appel par section) ; relecture : 4 défauts au 1er essai → prompt corrigé → 0 défaut aux contrôles, + 3 corrections à la main ; cache LLM et politique 429 ; `LICENSE-CONTENT.md`.
- **Bloqué** : validation du catalogue par Badr (D1) — `"validated": false` en attendant.
- **Chiffres** : 21 notions issues des 10 sections numérotées, 2 à 8 pages par notion, 3 à 5 idées clés ; 20 appels Gemini (2 générations × 10), 1 min 30 par génération (pause 6 s incluse), 0 erreur 429 ; 45 tests passés.

## Étape 3 — Indexation (2026-10-20)
- **Fait** : découpage en tokens e5 (D9), vecteurs « passage: », table `chunks` (pgvector) remplie, recherche top-k cosinus ; 3 recherches vérifiées à la main (EN, FR, paraphrase) ; tests des préfixes verts ; 1 bug trouvé par les tests (INSERT vide).
- **Bloqué** : remplissage de Neon à lancer depuis Windows (`uv run python -m rag.ingest`) : l'environnement Linux n'atteint pas Neon. Base locale pgvector remplie.
- **Chiffres** : 284 morceaux (249 tokens en moyenne, max 300, 1 à 5 par page) ; vectorisation 21 s sur CPU (Linux 4 cœurs) ; recherches manuelles : bonne page dans le top 4 pour 3/3, en 1re position pour 1/3 (EN random forest) — FR rétropropagation : 1re bonne page au rang 3 ; paraphrase surapprentissage : rang 4 ; 58 tests passés (dont 1 avec base).

## Étape 4 — Évaluation de la recherche (2026-10-20)
- **Fait** : 35 questions bilingues (10 dev, 20 test, 5 pièges) ; `eval_retrieval` (hit@4, MRR@10, sans LLM) ; 3 réglages sur dev ; test lancé une fois ; tableau dans le README ; trou du catalogue repéré (pages 279-280 : exactitude, précision, rappel sans notion).
- **Bloqué** : relecture des questions par Badr (`"validated": false`).
- **Chiffres** : dev EN hit@4 1,000 / MRR 1,000, FR 0,900 / 0,775 (identique sans fin de chapitre ; sans préfixe : EN MRR 0,950, FR 0,833) ; **test EN hit@4 0,850 / MRR 0,703 ; FR 0,750 / 0,604** (écart +0,099) ; top-1 pièges 0,746-0,862 vs questions 0,814-0,900 (test) ; 67 tests passés.

## Étape 5 — Fine-tuning (2026-10-20)
- **Fait** : 568 paires EN/FR par Gemini ; décontamination (8 retirées) ; entraînement MNRL sur CPU ; réindexation sous un 2e `embedding_model` ; test base vs fine-tuné ; fiche du modèle et script de publication.
- **Bloqué** : publication sur le Hub → il faut `HF_TOKEN` (écriture).
- **Chiffres** : 57 appels Gemini en 7 min 44 (0 erreur 429) ; 560 paires gardées ; 70 pas (2 époques, lot 16) en 414 s sur CPU Linux 4 cœurs ; modèle 466 Mo ; test base → fine-tuné : EN hit@4 0,850 → 0,950, MRR 0,703 → 0,722 ; FR hit@4 0,750 → 0,800, MRR 0,604 → 0,611 ; 73 tests passés.

## Étape 6 — Agent LangGraph (2026-10-20)
- **Fait** : graphe routeur → answer (recherche, génération, vérification des citations, 1 nouvel essai, not_found) | quiz | plan ; réécriture de la requête en anglais par le routeur ; champ `found` ; nouvel essai après 5xx ; client Spring + mode dégradé ; éval des réponses ; tests sans réseau.
- **Bloqué** : rien (Spring arrive à l'étape 9 ; mode dégradé en attendant).
- **Chiffres** : test (modèle fine-tuné) EN correct 19/20, refus 5/5 ; FR correct 19/20, refus 5/5 ; bonne page dans le top 4 : 19/20 dans les deux langues (FR sans réécriture : 16/20) ; latence médiane 8,3 s EN (pendant des 503 Gemini) / 2,8 s FR ; 1 repli du routeur sur les règles (503) ; ~110 appels Gemini ; 101 tests passés.

## Étape 7 — API, RAGAS, Feynman (2026-10-20)
- **Fait** : FastAPI complète (health, chat, notions, feynman, quiz, quiz/result, mastery, plan, book.pdf) ; juge Feynman + note calculée par le code ; RAGAS ; jeu Feynman à l'aveugle (20 explications) ; Dockerfile de l'API ; parcours réel vérifié dans Chromium (question → réponse vérifiée → page 327 ouverte et passage surligné).
- **Bloqué** : accord Feynman ±1 → il faut les 20 notes humaines à l'aveugle (Badr).
- **Chiffres** : RAGAS (20 questions test EN, juge = gemini-3.5-flash-lite) fidélité 0,934, pertinence 0,931 ; 15/20 réponses à fidélité 1,0 ; plus basse 0,67 (test10, la réponse fausse de l'étape 6) ; ~60 appels Gemini ; 122 tests (121 passés, 1 ignoré sans base de test).

## Étape 8 — Study Desk (2026-10-20)
- **Fait** : Next.js 16 (App Router) : `/study` (chat + PDF, page citée ouverte et passage surligné), `/feynman`, bouton FR/EN, proxy `/api/*`, style papier et encre, raccourci `/`, `aria-live` ; vérifié dans Chromium (0 erreur JS) ; captures dans le README.
- **Bloqué** : vidéo v1 (à tourner par Badr). Carte et quiz : étape 9.
- **Chiffres** : `next build` OK (6 routes) ; PDF 37,3 Mo relayé par le proxy ; surlignage : 4 éléments marqués (seuil 4) → 2 (seuil 15) ; Feynman réel : 2 idées sur 3 → 3/5 ; 80 paquets npm.

## Étape 9 — Spring Boot et maîtrise (2026-10-20)
- **Fait** : service Spring Boot 4.1.1 (POST /api/scores, GET /api/notions/weak, GET /api/mastery, schéma `app`) ; carte de maîtrise (tuiles colorées, plan de révision, graphique) ; page quiz (touches 1-4, correction immédiate, page source) ; boucle de bout en bout vérifiée dans Chromium ; `scripts/dev.ps1`.
- **Bloqué** : rien. `dev.ps1` écrit pour Windows, non exécuté ici (environnement Linux).
- **Chiffres** : 11 tests Spring (5 règles + 6 endpoints) ; démarrage 3,4 s ; boucle : Feynman CNN 2/5 enregistré → plan [k-means 1,5 ; CNN 2,0] → quiz sur k-means, CNN + 1 notion au hasard → k-means (5+2+1)/3 = 2,67, CNN (0+2)/2 = 1,0 ; 2 bugs trouvés en vrai (constructeur double, 500 au lieu de 400) ; 0 erreur JS.

## Étape 10 — CI, Docker, mesures (2026-10-20)
- **Fait** : GitHub Actions (python, java, web, compose avec `/health`) ; 3 images non-root (api, core, web) construites et lancées ensemble en compose : base vide → `/chat` 503 avec la commande (bug 500 corrigé) → indexation dans le conteneur → recherche OK ; latence `/chat` et Lighthouse mesurés ; README final.
- **Bloqué** : tag `v1.0` (validations humaines, notes Feynman, vidéo) ; quota AI Studio à relever ; `dev.ps1` non testé sous Windows.
- **Chiffres** : `/chat` médiane 2,73 s, p90 3,17 s (min 2,33, max 5,55 ; 20 appels, dev 19/20 corrects) ; Lighthouse 13.5 : 98-100 en performance, 100 ailleurs (4 mesures) ; images api 2,97 Go, core 557 Mo, web 336 Mo ; indexation en conteneur 284 morceaux en 23 s ; 123 tests Python (122 passés, 1 ignoré), 11 tests Spring ; 1re CI verte : python 54 s (123 tests, base comprise), java 22 s, web 33 s, compose 1 min 58 s.

## Étape 11 — Plusieurs cours, nouvelle interface (2026-10-20)
- **Fait** : registre `course/courses.json` + `course.add` ; `course_id` dans `chunks` et dans les notes Spring (migrations testées) ; 2e cours Introductory Statistics 2e (ch. 12) ajouté et interrogé ; interface refaite (critique, système de design, polices locales OFL, barre latérale + sélecteur de cours, Bibliothèque, mobile, sombre) ; audit d'accessibilité ; règle « réécrire seulement pour traduire » ; `docs/FUNCTIONAL-REQUIREMENTS.md`.
- **Bloqué** : éval complète des réponses à relancer (quota gratuit épuisé : un appel a pris 2 min 30 s) ; catalogue statistics à relire (sections de TP faibles) ; pas de jeu d'éval pour ce cours ; notes Feynman humaines toujours en attente.
- **Chiffres** : statistics : 61 pages, 108 712 caractères, 135 morceaux (embeddings 66 s), 11 notions, 2 min 58 s ; migration : 568 morceaux rattachés, 7 notes locales rattachées par SQL ; réponses (prompts multi-cours) EN 18/20, FR 19/20, pièges 5/5 et 5/5 ; test02 corrigé (page 279 citée) ; axe-core 0 violation (24 combinaisons + 5 états, après 4 défauts corrigés) ; Lighthouse mobile 94-100 en performance, 100 en accessibilité, bonnes pratiques, SEO (carte mobile 87 → 94 avec le graphique chargé à part) ; tests : 144 Python (143 + 1 base), 13 Spring.

## Étape 12 — Importer un manuel depuis l'interface (2026-10-20)
- **Fait** : upload d'un PDF dans la Bibliothèque (chapitres du sommaire ou plage de pages, licence, auteurs, case de droits), traitement en arrière-plan avec suivi, Réessayer, Supprimer ; cours importés dans `data/` ; essai réel dans le navigateur ; 2 défauts corrigés (dernier chapitre, sections de résumé).
- **Bloqué** : rien de nouveau ; l'upload fait confiance à l'utilisateur pour les droits et les données personnelles (case à cocher).
- **Chiffres** : Introduction to Python Programming : 9,96 Mo, 397 pages, 15 chapitres détectés ; chapitre 5 → 22 pages, 33 passages, 5 notions (6 avant la règle des résumés) ; réponse vérifiée p. 125 et 143 ; axe-core 0 violation (formulaire, traitement, 6 pages × 4 variantes) ; Lighthouse Bibliothèque 97/100/100/100 mobile, 100 partout ordinateur ; 158 tests Python (+ 1 base), 13 Spring.

## Étape 13 — Démo publique sans appel LLM (2026-10-25)
- **Fait** : `scripts/build_demo.py` (vrai agent, une fois) → `frontend/demo/data.json` ; `DEMO_MODE=1` : routes `/api/*` et pages servies par Next.js seul, notes dans un cookie, bannière démo, questions et explications d'exemple, lecteur vers openstax.org, Bibliothèque en lecture seule ; Vitest + test « aucune requête sortante » ; `npm test` en CI ; README (héberger la démo).
- **Bloqué** : déploiement public à faire avec le compte de Badr (Vercel ou autre) : lien [X].
- **Chiffres** : démo : 11 réponses (10 vérifiées, 1 refus), 36 questions de quiz, 3 explications notées 3/5, 85 Ko ; cookie au pire 1 765 octets ; parcours Chromium : 0 connexion sortante du serveur, 0 requête externe du navigateur, axe-core 0 violation (8 états) ; tests : 18 Vitest, 164 Python (+ 1 base), 13 Spring.

## Étape 14 — Évaluation de régression en CI (2026-10-25)
- **Fait** : mode hors ligne du LLM (`LLM_OFFLINE`, `LLM_CACHE_DIR`) ; `eval/regression.py` (check / record) ; 112 réponses enregistrées dans `eval/replay/` ; seuils `eval/thresholds.json` ; job CI `eval` (base pgvector, téléchargement du livre, indexation, porte, tableau dans le résumé du job) ; régression volontaire démontrée.
- **Bloqué** : rien. Le fine-tuné ne peut pas être évalué en CI tant qu'il n'est pas publié sur le Hub.
- **Chiffres** : e5 de base, jeu test : hit@4 EN 0,85 / FR 0,75, MRR 0,703 / 0,604 (identiques à l'étape 4 : reproductible) ; réponses EN 16/20, FR 18/20, pièges 5/5 et 5/5 ; enregistrement 11 min (112 appels) ; rejeu hors ligne 21 s, 0 miss ; régression (MiniLM anglais) : FR hit@4 0,60, MRR 0,514, code de sortie 1, et en CI (run 40222183740 : python vert, eval rouge, 6 erreurs) ; CI sur main : mêmes chiffres qu'en local, 0 miss, job eval 103 s ; tests : 173 Python (+ 1 base), 18 Vitest.

## Étape 15 — Répétition espacée FSRS (2026-10-25)
- **Fait** : Spring `GET /api/scores` (historique daté) ; `agent/review.py` (py-fsrs 6.3.2, rejeu des notes) ; `GET /review` ; quiz : notions dues d'abord ; question passée non notée ; carte « Prochaines révisions » sur la page Progression (FR/EN, mobile, sombre).
- **Bloqué** : rien. Démo publique sans FSRS (pas de dates dans le cookie).
- **Chiffres** : 1re note « bonne » le 1er janvier 9 h → révision le 3 ; 2e le 3 → le 14 ; échec le 14 → le 16 (tests à dates fixes) ; base locale : 12 notes du 20 octobre → 4 notions en retard de 3 à 4 jours ; question passée : 12 notes avant, 12 après ; axe-core 0 violation (FR bureau, EN mobile sombre) ; tests : 190 Python (+ 1 base), 16 Spring, 20 Vitest ; porte de régression : 0 miss.

## Étape 16 — Quiz aux gestes et « Passer » (2026-10-25)
- **Fait** : `lib/gestures.ts` (comptage des doigts, stabilisation) ; `GestureCam` (MediaPipe dans le navigateur, caméra désactivée par défaut, anneau de progression, annonces `aria-live`) ; Passer (touche P, bouton, poing 1,5 s) ; résumé des questions passées ; journal `quiz_answer` dans Spring ; CSP qui bloque la télémétrie de MediaPipe ; démo compatible.
- **Bloqué** : pas de vraie main devant une vraie caméra ici : test avec une fausse caméra (vidéo d'une image d'exemple) ; à refaire devant une webcam sous Windows.
- **Chiffres** : fausse caméra « victoire » → réponse 2 en 0,9 s ; poing → question passée en 1,4-1,6 s ; axe-core 0 violation (/quiz caméra active) ; question passée en vrai : 12 → 13 notes (seule la notion répondue), statut SKIPPED en base ; WASM 13 Mo (+ 12 Mo de secours sans SIMD) servis par le site, modèle 7,8 Mo ; tests : 193 Python (+ 1 base), 22 Spring, 34 Vitest.

## Étape 17 — Comptes : Spring Security et JWT (2026-10-25)
- **Fait** : comptes Spring (BCrypt, JWT HS256 7 jours, `JWT_SECRET`) ; toutes les données par utilisateur ; 401 sans jeton, 403 sur les données d'un autre ; relais du jeton Next.js → FastAPI → Spring ; page `/login`, menu de compte, état « déconnecté » ; vérification de bout en bout ajoutée au job CI compose.
- **Bloqué** : rien. À faire de ton côté : ajouter `JWT_SECRET` (32 caractères ou plus) dans ton `.env` avant de lancer Spring.
- **Chiffres** : en vrai : inscription 201, doublon 409, mauvais mot de passe 401, Spring sans jeton 401, jeton modifié 401, Ada lit Ada 200, Bob lit Ada 403 ; données isolées (Bob ne voit pas les notes d'Ada) ; hash `$2a$10$` en base ; cookie HttpOnly non lisible par la page ; axe-core 0 violation (/login) ; 1 défaut trouvé en vrai (colonne NOT NULL sur table non vide) ; tests : 204 Python (+ 1 base), 37 Spring, 41 Vitest.

## Étape 18 — Présence, objectif et trophées (2026-10-25)
- **Fait** : sessions d'étude (Spring, temps impossible refusé), objectif quotidien avec fuseau, résumé (aujourd'hui, série, 7 jours, total), 6 trophées ; `lib/presence.ts` + `PresencePanel` (caméra désactivée par défaut, Face Detector 1 image/s) ; carte objectif et trophées sur la page Progression ; quiz de 3 ou 5 questions ; même chose dans la démo (cookie).
- **Bloqué** : pas de test avec de vraies personnes (à faire avec consentement, comme prévu par le plan) ; test caméra fait avec une fausse caméra.
- **Chiffres** : fausse caméra : en étude → absent à 10 s (6 s comptées, les secondes sans visage retirées) → retour à 16 s, total 14 s, 2 envois acceptés ; 320×240 : 0 visage sur 20 images, 640×480 : 1 visage par image (défaut corrigé) ; 3 jours simulés à 30 min → Premier pas, Objectif atteint, Régulier attribués par Spring ; démo : 0 requête sortante ; axe-core 0 violation (/study session active) ; tests : 211 Python (+ 1 base), 51 Spring, 56 Vitest.

## Étape 19 — Traçabilité des appels LLM (2026-10-25)
- **Fait** : traçage MLflow (span par requête et par appel LLM : latence, jetons, cache, 429/5xx), coupé par défaut ; télémétrie MLflow coupée ; `eval/llm_traces.py` (rapport) ; mesure réelle à deux cadences ; latence `/chat` remesurée.
- **Bloqué** : rien.
- **Chiffres** : 20 requêtes, 40 appels réels par série ; pause 6 s : 0 % de 429, appel LLM médiane 1,22 s / p90 1,42 s, `/chat` médiane 2,74 s / p90 3,43 s, 19/20 corrects ; rafale : 4 erreurs 429, 7,5 % des appels, 15 % des requêtes, 1 appel en échec (routeur de secours), `/chat` max 60,91 s ; 25 226 jetons d'entrée et 2 850 de sortie (≈ 1 310 par requête) ; tests : 216 Python (+ 1 base), 51 Spring, 56 Vitest.

## Étape 20 — Aperçu de la caméra et erreurs claires (2026-11-01)
- **Fait** : le quiz aux gestes dessine le squelette de la main (21 points, bouts des doigts levés en couleur) sur l'aperçu de la caméra (320 px) et affiche le nombre de doigts lus ; message précis quand la caméra ne démarre pas (refusée, occupée, absente, adresse non sécurisée, modèle) sur le quiz et le panneau de présence ; plus de caméra laissée allumée si on la coupe pendant la demande d'autorisation ; une erreur de détection arrête la caméra avec un message au lieu de figer l'aperçu.
- **Bloqué** : un test réel sous Windows reste à faire. Avec une fausse caméra, `npm run dev` marchait déjà : la panne vue sur le PC venait sans doute de l'environnement (caméra occupée, autorisation, adresse), que l'ancien message ne disait pas.
- **Chiffres** : fausse caméra (signe V) → « 2 doigts levés », squelette 640×480 dessiné, réponse 2 choisie en 0,8 s ; erreurs `NotAllowedError`, `NotReadableError`, `NotFoundError` → 3 messages distincts ; tests : 216 Python (+ 1 base), 51 Spring, 59 Vitest.

## Étape 21 — Mise à jour et fiabilité, v2.1 (2026-12-22)
- **Fait** : toutes les dépendances à jour (Python, npm, Spring Boot 4.1.4, actions GitHub) ; chaque panne a son message, sa commande et « Réessayer » ; état des services dans la Bibliothèque ; `check_env` va jusqu'au bout et teste aussi l'index et Spring ; `dev.ps1` dit ce qui manque, attend les services puis ouvre le site ; conversation gardée dans l'onglet ; mode présence nommé dans l'interface ; déconnexion possible sur téléphone.
- **Défauts corrigés** : clé Gemini absente ou refusée, base éteinte → « 500 » affiché comme un quota saturé ; cours non indexé → « absent du livre » ; Entrée ou « Passer » répétés à la dernière question → notes enregistrées plusieurs fois ; Ctrl+P et Ctrl+1 répondaient au quiz ; deux inscriptions simultanées → 500 (maintenant 409) ; `/courses` appelé deux fois par page et une requête SQL par cours.
- **Bloqué** : pas de clé Gemini sur la machine de test : réponses vérifiées par rejeu, pas par de nouveaux appels. Le test avec une vraie webcam sous Windows reste à faire.
- **Chiffres** : pip-audit runtime : 0 faille connue (6 paquets touchés avant) ; npm audit : 0 ; pypdf 7 : 0 page différente sur 111 ; porte de régression identique (hit@4 0,85 / 0,75, MRR 0,703 / 0,604, 16/20 et 18/20, pièges 5/5 et 5/5, 0 miss) ; fausse caméra : 1 et 2 doigts lus, visage détecté, aucune requête hors du site et du modèle ; axe-core 0 violation (5 pages, bureau clair FR et mobile sombre EN) ; tests : 236 Python (dont 1 base), 52 Spring, 71 Vitest.

## Étape 22 — Performance de la réponse par geste (2026-12-25)
- **Fait** : détection de la main dans un Web Worker ; aperçu affiché sans attendre le modèle ; une image ratée met le compte à rebours en pause au lieu de l'annuler ; « 3 » avec le pouce reconnu ; une main immobile ne répond plus deux fois.
- **Bloqué** : pas de vraie webcam ni de carte graphique ici : mesures faites avec une fausse caméra (vidéos) et des photos publiques, scripts de mesure hors du dépôt. La première lecture de la main n'arrive pas plus tôt qu'avant.
- **Chiffres** (avant → après, 3 essais) : fil de la page occupé 54-58 % → 6-7 % ; fluidité 46-48 → 60 images/s ; plus long blocage 0,2 s → aucun ; aperçu 0,7-1,2 s → 0,1 s ; détections 15 → 20 par seconde ; vidéo avec 3 images floues sur 16 : aucune réponse en 12 s → réponse 1,2 s après la première main ; 360 photos de test HaGRID, 335 mains trouvées, bien lues : 302 (90,1 %) → 331 (98,8 %) ; tests : 77 Vitest (71 avant).

## Étape 23 — Questions libres dans la démo publique (2026-12-25)
- **Fait** : API publique réduite (`api/public.py`) avec un modèle ouvert sur Groq, e5 sans torch, limites par visiteur et par jour, retour aux réponses préparées en cas de panne, bandeau qui prévient l'utilisateur, configuration Vercel, job CI `public`.
- **Bloqué** : pas encore de clé Groq : tout le parcours est testé avec un faux serveur Groq ; la qualité des réponses de `gpt-oss-120b` reste à mesurer ([X]/20). L'API publique n'est pas encore déployée.
- **En ligne** (2026-12-25) : la démo simple (`main`) est sur https://study-mate-ten-tawny.vercel.app. Vérifié sur le vrai site : pages, réponse avec citations, Feynman, quiz complet, affichage téléphone, démarrage de la caméra (fausse caméra) ; 0 erreur dans le navigateur.
- **Chiffres** : paquet Vercel 410 Mo, démarrage 4,2 s, mémoire maximale 0,66 Go ; e5 int8 : hit@4 0,85 EN / 0,80 FR ; tests : 258 Python, 85 Vitest (77 avant).

## Étape 24 — OpenRouter à la place de Groq (2026-12-25)
- **Fait** : fournisseur OpenRouter (`langchain-openai`), 20 questions par jour pour tout le site, textes du site et README à jour ; `agent/groq_chat.py` supprimé ; clé valide, premières vraies requêtes.
- **Bloqué** : aucun modèle gratuit d'OpenRouter ne convient à un site public ; qualité ([X]/20) non mesurée. Prochaine piste : Cloudflare Workers AI (quota propre au compte).
- **Chiffres** (essais du 25/12, 19 h 13-19 h 21 UTC) : GLM-5.3 saturé 5 fois sur 5 ; Gemma 4 31B a répondu 1 fois puis saturé 4 fois, et ignore le schéma ; INTELLECT-4 a accepté 1 requête sur 5 en une minute, et peut s'entraîner sur les textes ; Flint 1.1 : 15,5 s pour un aiguillage, plus de 75 s sans réponse pour une question. Tests : 256 Python (+ 2 qui demandent une base), 85 Vitest.

## Étape 25 — Cloudflare Workers AI (2026-12-25)
- **Fait** : fournisseur Cloudflare avec `gpt-oss-120b` ; limite de 100 questions par jour ; erreurs Feynman vérifiées par le code ; parcours complet testé dans le navigateur avec le vrai modèle (question libre EN et FR, hors sujet, réponse préparée, Feynman).
- **Bloqué** : API publique pas encore déployée (base Neon publique et deuxième projet Vercel à créer). Feynman à revérifier avec Gemini.
- **Chiffres** : 17/20 EN et 16/20 FR (Gemini : 16/20 et 18/20), pièges 5/5 et 5/5 ; médiane 4,5 s et 4,8 s, maximum 7,7 s ; 100 appels, 71 384 jetons lus, 11 480 écrits, 3 054 neurons calculés avec le tarif publié. Feynman, 20 explications : 12 erreurs relevées avant et après ; un oubli compté comme erreur avant, aucun après. Tests : 259 Python (+ 2 qui demandent une base), 85 Vitest.

## Étape 26 — Paquet de l'API sous la limite de Vercel (2026-12-26)
- **Fait** : modèle e5 téléchargé au démarrage (`rag/fetch_model.py`), installation réduite (`scripts/install_public.sh`), statistiques d'`onnxruntime` coupées, contrôle de taille en CI. Le paquet construit par l'outil de Vercel a été démarré tel quel et répond avec le vrai modèle.
- **Bloqué** : premier déploiement de l'API refusé (410 Mo). Relancé après la fusion, avec la nouvelle commande d'installation dans les réglages du projet Vercel. L'API est maintenant en ligne : `/health` répond `ok`, donc la base est lue et le modèle est chargé.
- **Chiffres** : paquet 410 → 208 Mo (limite 225) ; démarrage 12,9 s avec le téléchargement ; mémoire maximale 0,8 Go ; réponses en 5,2 s et 2,3 s. Tests : 261 Python (+ 2 qui demandent une base), 85 Vitest.
- **Site public testé** : 7 appels en direct sur 7 ont abouti, dont 6 chronométrés entre 4,6 et 10,4 s (FR et EN, les deux livres, Feynman) ; les 2 questions hors du cours sont refusées ; réponses préparées en 0,2 s ; aucune erreur de page.

## Étape 27 — Projet complet relancé de bout en bout (2026-12-28)
- **Fait** : base, API, Spring et site lancés ensemble, puis parcourus dans un vrai navigateur : compte, question, refus hors cours, Feynman, quiz à la main (caméra simulée), présence, plan, import d'un PDF.
- **Corrigé** : l'import échouait quand deux parties du livre donnaient la même notion, ou moins de 3 notions ; un quiz demandant plus de questions que de notions plantait ; certaines réponses finissaient par « \n ».
- **Chiffres** : PDF de 14 pages importé en 5 s (32 passages, 2 notions), avec les réponses du modèle déjà en cache. Tests : 267 Python (+ 2 qui demandent une base).

## Étape 28 — Ports déjà pris (2026-12-28)
- **Constaté** : sur le PC, `dev.ps1` ouvrait un autre projet. Cause probable : ce projet occupait déjà un port de StudyMate, ce que le script ne vérifiait pas.
- **Fait** : `dev.ps1` vérifie les ports 3000, 8000 et 8080 avant de démarrer, et nomme le programme à fermer. Testé avec PowerShell 7 sous Linux, avec une commande de port simulée ; pas encore sous Windows.

## Étape 29 — Projet complet dans GitHub Codespaces (2026-12-28)
- **Fait** : `.devcontainer/` lance tout le projet dans le navigateur (base, API, Spring, web, deux livres indexés) ; un test GitHub Actions ouvre le même conteneur et vérifie chaque service.
- **Corrigé** : dans l'image Docker, l'API ne pouvait pas écrire le cache des réponses du modèle, donc chaque réponse aurait échoué ; la CI n'appelle pas le modèle et ne le voyait pas.
- **Bloqué** : réponses avec Gemini dans Codespaces non testées (la clé est chez Badr).

### Quota Gemini (AI Studio → Rate limit, offre gratuite)
| Modèle | Requêtes/min | Requêtes/jour | Tokens/min | Relevé le |
| --- | --- | --- | --- | --- |
| gemini-3.5-flash-lite | [X] | [X] | [X] | [X] |
