"""Write the .ico used by the exe and installer from the same drawing as the tray icon."""
from pathlib import Path

from route_pacing_planner.ui import icon_image

out = Path(__file__).with_name("route-pacing-planner.ico")
icon_image().save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)])
print("Wrote", out.name)
