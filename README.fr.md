# YouTube Music Local pour Music Assistant

[English](README.md) · **Français**

Un provider [Music Assistant](https://music-assistant.io/) pour YouTube Music, sans compte. Il tourne dans
l'image officielle de Music Assistant, sans la modifier : le dossier `ytmusic_local/` est monté dans le
dossier des providers de l'image, comme un composant personnalisé Home Assistant dans `custom_components`.

## Fonctions

- **Catalogue** : recherche, artistes (tous leurs titres, albums et singles), albums et playlists de YouTube
  Music, sans compte.
- **Pages complètes pour tes artistes et albums** : ils sont liés à YouTube Music en arrière-plan. Un album
  dont tu n'as qu'un titre montre tous ses titres, un artiste tous les siens. Rien n'est téléchargé ni
  ajouté à la bibliothèque. Un album n'est lié que s'il contient les titres que tu as ; sans
  correspondance sûre, sa page reste telle quelle et il est recherché à nouveau un mois plus tard.
- **Titres officiels uniquement** dans la recherche, la radio, les albums et les meilleurs titres : les enregistrements
  des labels, pas les clips ni les uploads.
- **Radio** (« Don't stop the music ») : la radio YouTube Music du titre, titres officiels uniquement.
  Lancée depuis un clip, elle repart du titre officiel.
- **Découvrir** : deux lignes sur la page Découvrir, « Découvertes » (nouveaux titres des artistes que tu
  écoutes) et « Nouveaux artistes », tirées des radios des titres écoutés ces 30 derniers jours. Un nouvel
  artiste doit être proposé par deux graines, une chanson n'apparaît qu'une fois, les titres écoutés
  récemment sont écartés. Recalculées toutes les 4 heures, leurs titres alors téléchargés à l'avance, un par
  un : une découverte démarre tout de suite.
- **Comptines à part** : elles ont leur propre ligne, « Comptines », et n'influencent pas les autres. Elles
  sont reconnues grâce à une liste d'artistes et de mots, modifiable dans les réglages.
- **Nouveautés** : le dernier album et le dernier single des 30 artistes qui ont le plus de titres dans la
  bibliothèque, s'ils sont de cette année (ou de l'an dernier jusqu'en mars). Mises à jour chaque jour.
- **Explorer** : la page Explorer de YouTube Music, dans deux autres lignes de Découvrir, « Humeurs et
  moments » (humeurs, chacune une liste de playlists) et « Classements France » (playlists des clips les
  plus vus et artistes du moment), et dans Parcourir, où « Humeurs et genres » ajoute les genres. En
  français, mis à jour chaque jour.
- **Lecture depuis un cache local** : une seule extraction yt-dlp par titre, environ 1,8 s (AAC ~130 kb/s
  du client visionOS de YouTube, servi tout de suite ; sinon les clients par défaut de yt-dlp, Opus, environ
  8 s car YouTube les fait attendre la pub de début), les 3 titres suivants de la file téléchargés à
  l'avance, comme le premier résultat d'une recherche et le premier titre d'un album ouvert. Au-delà de la
  taille du cache (20 Go par défaut), les titres écoutés il y a le plus longtemps en
  sortent. Une recherche, une écoute ou un téléchargement à l'avance ne remplit que le cache, jamais le
  dossier de musique.
- **♥ sur un titre** : le premier ♥ (ou « Ajouter à la bibliothèque ») le copie dans le dossier de musique
  en `<Artiste>/<Titre>.m4a` (ou `.opus`), tagué depuis YouTube Music (artistes, titre, album, année,
  pochette), avec les paroles synchronisées de LRCLIB dans `<Titre>.lrc`. Un titre déjà dans la
  bibliothèque (même enregistrement, ou même fichier déplacé par beets) n'est pas recopié. Retirer le ♥
  ensuite garde le fichier et le titre dans la bibliothèque ; pour le supprimer, utiliser « Retirer de la
  bibliothèque » (ci-dessous).
- **Ajouté à une playlist** : un titre ajouté à une de tes playlists créées dans Music Assistant est copié
  de la même façon (le retirer de la playlist garde le fichier). Music Assistant n'accepte que des fichiers
  locaux dans une playlist `.m3u` : mettre d'abord un ♥, le titre peut y être ajouté quelques secondes
  plus tard, une fois copié (le dossier de musique est relu après chaque copie).
- **♥ sur une playlist YouTube Music** : importée une fois dans le dossier de musique, listée dans
  `<bibliothèque>/Playlists/<nom>.m3u`.
- **Retirer de la bibliothèque** (un fichier local) : déplacé dans `<bibliothèque>/.trash` et retiré des
  playlists `.m3u`, supprimé après 30 jours.
- **Pochettes après un déplacement** : les images de la bibliothèque qui pointent vers un fichier déplacé
  sont retirées toutes les heures.
- **Dossier de musique relu toutes les heures** (Music Assistant le fait toutes les 12 heures) : les
  titres tagués par beets la nuit ou remis à la main arrivent dans la bibliothèque, et dans les playlists
  intelligentes, dans l'heure.
- **Se répare tout seul** : quand 3 titres de suite échouent ou passent par la voie lente, un yt-dlp plus
  récent est installé et chargé, sans redémarrage (toutes les 6 heures au plus).
- Les vidéos de plus de 12 minutes et les directs ne sont pas lus.

## Installer

Music Assistant n'a pas de dossier pour les providers personnels : il charge les dossiers de son propre
`music_assistant/providers/`. Cloner ce repo sur un tag de release et y monter le dossier du provider, en
lecture seule :

```bash
git clone --branch v1.6.0 https://github.com/0jety0/music-assistant-ytmusic-local.git music-assistant/provider
```

```yaml
services:
  music-assistant:
    image: ghcr.io/music-assistant/server:latest
    container_name: music-assistant
    restart: unless-stopped
    network_mode: host  # découverte des lecteurs (Chromecast, AirPlay...)
    volumes:
      - ./music-assistant/data:/data
      - ./music-assistant/provider/ytmusic_local:/app/venv/lib/python3.14/site-packages/music_assistant/providers/ytmusic_local:ro
      - /chemin/vers/musique:/media/music
      - /chemin/vers/cache:/media/music-assistant-youtube-cache
    environment:
      - YTMUSIC_LOCAL_LIBRARY_DIR=/media/music  # où un titre marqué d'un ♥ est copié
```

Puis dans Music Assistant : Paramètres → Providers → Ajouter → **YouTube Music Local**.

- **Mise à jour de Music Assistant** : comme d'habitude, tirer l'image. Le workflow `check` lance le
  provider dans chaque nouvelle image officielle, chaque nuit, et échoue (mail de GitHub) si une mise à
  jour le casse.
- **Mise à jour du provider** : `git -C music-assistant/provider fetch --tags && git -C
  music-assistant/provider checkout vX.Y.Z`, puis redémarrer Music Assistant. Retour arrière : revenir au
  tag précédent.
- **Le chemin du montage contient la version de Python** (`python3.14`). Quand Music Assistant en change,
  le provider n'est plus trouvé (Music Assistant démarre sans lui) et la vérification échoue : changer le
  chemin dans le compose, dans `scripts/check-official-image.sh` et dans les deux README.

## Réglages

| Réglage | Par défaut | |
|---|---|---|
| Library folder | `YTMUSIC_LOCAL_LIBRARY_DIR` | Où un titre marqué d'un ♥ est copié ; vide et sans variable : pas de copie |
| Cache folder | `/media/music-assistant-youtube-cache` | Titres téléchargés, lus depuis là |
| Children's music | quelques artistes, « comptine », « berceuse » | Artistes, ou mots d'un nom d'artiste ou d'un titre |
| Cache size (MB) | 20480 | 0 : pas de limite |
| Clear the cache | | Supprime tous les titres téléchargés |

## Développer

```bash
mise run lint       # ruff, shellcheck
mise run typecheck  # pyright (tout sauf le lien avec Music Assistant)
mise run test       # pytest
mise run check-ma   # le provider dans la dernière image officielle (Docker)
```

L'organisation des fichiers est décrite dans le [README anglais](README.md#develop).

## Publier une version

1. Ajouter la version dans `CHANGELOG.md` et la mettre dans `pyproject.toml`, puis commiter.
2. Taguer et pousser : `git tag -a vX.Y.Z -m vX.Y.Z`, puis pousser `main` avec le tag (`--follow-tags`).
   Une fois les vérifications passées, le workflow publie la release GitHub avec la section de la version
   dans `CHANGELOG.md`.

## Avertissement

Projet personnel pour un serveur maison, fourni tel quel. À utiliser dans le respect des conditions
d'utilisation de YouTube et des droits des ayants droit.

## Crédits

- [ytmusicapi](https://github.com/sigma67/ytmusicapi) : YouTube Music sans compte.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) : téléchargement de l'audio.
- [LRCLIB](https://lrclib.net/) : paroles.
- [Music Assistant](https://github.com/music-assistant/server) : le serveur et son image officielle.
- Inspiré de [giantorth/music-assistant-yt-dlp](https://github.com/giantorth/music-assistant-yt-dlp), un
  provider yt-dlp pour Music Assistant.

Licence : [MIT](LICENSE).
