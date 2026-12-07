# Médias de la page d'accueil (front-office)

| Fichier | Rôle | Source |
|---|---|---|
| `reloop-market-accueil.mp4` | film de présentation, 30,69 s, H.264 1260×720 24 i/s + AAC 32 kHz stéréo, voix française | fichier fourni `Create_a_complete_polished_30-second_homepage_brand_film_for_ReL.mp4` (génération HeyGen), **remux sans ré-encodage** (`ffmpeg -c copy -movflags +faststart`) pour la lecture progressive |
| `reloop-market-accueil.webm` | même film, VP9 + Opus, 3,2 Mo, **source de secours** pour les navigateurs sans H.264 (dont le Chromium de test) | encodé depuis le MP4 ci-dessus (`ffmpeg -c:v libvpx-vp9 -crf 34 -c:a libopus -b:a 80k`) |
| `reloop-market-accueil-poster.jpg` | affiche légère (960 px) affichée avant tout chargement du média | image extraite à 4,0 s du même média |
| `reloop-market-accueil.fr.vtt` | sous-titres français, alignés sur la bande son du média final | texte de la narration, horodatage relevé mot à mot sur le média final |

Statut : le film est une **présentation** ; il ne constitue ni une preuve technique, ni une certification sectorielle. Résolution reçue : 720p (1080p demandé). Les visuels sont surtout automobiles ; l'aéronautique et l'industrie sont citées par la voix.
Remplacer le film : déposer un fichier de même nom, régénérer la vidéo/VTT, puis `npm run export:web -w @reloop/customer`.
