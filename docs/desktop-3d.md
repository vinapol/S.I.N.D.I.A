# SINDIA desktop — scan & pièces 3D

## Lancer

```bash
# Terminal 1 — API
make backend

# Terminal 2 — UI web (optionnel si tu lances desktop seul)
make frontend

# Terminal 3 — fenêtre desktop Tauri
make desktop
```

Si Vite tourne déjà sur `5175`, `make desktop` le **réutilise** (plus d’erreur « Port already in use »).

En navigateur seul (`make frontend`) : onglet **Pièces 3D** = import mesh local (sans IPC profondeur/photo).

## Stockage

- Meshes : `~/.sindia/meshes/`
- Photos jobs : `~/.sindia/photos/`

## Fonctions

| Action | Desktop | Navigateur |
|--------|---------|------------|
| Import OBJ/PLY/STL | oui | oui (File) |
| Viewer + bbox | oui | oui |
| Cotation 2 points | oui | oui |
| Navigation mains (paume/poing/2 index) | oui | oui |
| Export STL | oui | oui |
| Lier au graphe (`∈ pieces_3d` + fact) | oui | oui |
| Scan profondeur | démo STL (RealSense à brancher) | non |
| Photogrammétrie | job démo → mesh (COLMAP à brancher) | non |

## Pièce exemple

Bouton **Pièce exemple** → `public/meshes/exemple_equerre.stl` (équerre L 40×25×20 mm).

## Outils CAD intégrés

Installés dans le venv : **trimesh** + **cadquery**.

| Tool agent | Intent chat | Effet |
|------------|-------------|--------|
| `cad_make_box` | « crée une plaque 80x40x3 mm » | STL dans `~/.sindia/meshes` |
| `cad_make_bracket` | « génère une équerre CAD » | Équerre L |
| `cad_mesh_info` | « dimensions du mesh …stl » | BBox / volume |
| `cad_backends` | « backends CAD ? » | trimesh / cadquery OK |

HTTP : `GET /cad/backends`, `POST /cad/make_box`, `POST /cad/make_bracket`.  
UI : boutons **Générer plaque** / **Générer équerre** dans Pièces 3D.

## IPC Tauri

- `sindia_desktop_status`
- `sindia_list_meshes` / `sindia_import_mesh` / `sindia_read_mesh_bytes`
- `sindia_depth_capture_demo`
- `sindia_photo_start` / `sindia_photo_tick`
- `sindia_export_mesh_copy`
