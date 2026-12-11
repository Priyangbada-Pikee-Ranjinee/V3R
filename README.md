# V3R – Vision-Based Rescue & Reconstruction

V3R is a Blender 5.2 add-on that converts drone footage into a 3D map and detects humans, animals, trees, vehicles, and boats to support search-and-rescue operations.

### Key Features
- 3D reconstruction using Déjà View.
- Object detection using YOLO.
- AMD GPU acceleration through DirectML.
- 3D point clouds, flight paths, and rescue target markers.
- Detection snapshots and CSV reports.

### Requirements
- Windows
- Python 3.11
- Git
- AMD Adrenalin driver
- Blender 5.2 (optional)

### Installation

```powershell
git clone https://github.com/Priyangbada-Pikee-Ranjinee/V3R
cd V3R
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
```

### GPU Test

```powershell
.venv-v3r\Scripts\python -m recon_server --selftest path\to\drone_clip.mp4 --device directml
```

Record GPU performance results in `docs/DECISIONS.md` under D-012.

### Usage
1. Open Blender 5.2.
2. Install the V3R add-on.
3. Select drone footage or a live stream.
4. Set flight altitude.
5. Press **Start** to generate the 3D map and rescue markers.

### License
GNU General Public License v3.0 or later.

**Authors:** Muhammad As-Adur Rahman Sajid, Priyangbada Pikee Ranjinee, Shahriar Tanveer, Abu Bakor Siddik, and Zeesad E Arham.
