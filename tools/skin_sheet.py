"""Render every skin on every fighter into one PNG (headless)."""
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame  # noqa: E402
import main as M  # noqa: E402

pygame.init()
pygame.display.set_mode((10, 10))
M.build_sprites()
CW, CH, LBL, HDR = 46, 58, 100, 70
ns, nk = len(M.SHIPS), len(M.SKINS)
sheet = pygame.Surface((LBL + CW * nk, HDR + CH * ns))
sheet.fill((18, 22, 40))
M.text(sheet, "SKY FIGHTER 2 v%s - %d FIGHTERS x %d SKINS" % (M.VERSION, ns, nk), 22, (255, 240, 200), sheet.get_width() // 2, 6)
for j, sk in enumerate(M.SKINS):
    x0 = LBL + j * CW
    M.text(sheet, sk["name"][:8], 10, (255, 255, 255), x0 + CW // 2, 44 + (j % 2) * 12, "c", False)
for i, sh in enumerate(M.SHIPS):
    y0 = HDR + i * CH
    pygame.draw.rect(sheet, (28, 34, 60) if i % 2 == 0 else (24, 28, 52), (0, y0, sheet.get_width(), CH))
    M.text(sheet, sh["name"], 14, (255, 255, 255), 6, y0 + 20, "l", False)
    for j, sk in enumerate(M.SKINS):
        img = M.skin_ship(sh["key"], sk["key"])
        sc = min(36.0 / img.get_height(), 40.0 / img.get_width(), 1.0)
        img = pygame.transform.smoothscale(img, (max(4, int(img.get_width() * sc)), max(4, int(img.get_height() * sc))))
        cx, cy = LBL + j * CW + CW // 2, y0 + 26
        th = M.skin_thrust(sh["thrust"], sk["key"])
        th = pygame.transform.smoothscale(th, (max(3, int(th.get_width() * sc)), max(3, int(th.get_height() * sc))))
        sheet.blit(th, (cx - th.get_width() // 2, cy + img.get_height() // 2 - 3))
        sheet.blit(img, (cx - img.get_width() // 2, cy - img.get_height() // 2))
        col = M.skin_trail_col(sk["key"], j * 0.1)
        bk = M.SPRITES[M.skin_bullet("pbullet_a" if sh["key"] == "aegis" else "pbullet2", sk["key"], j * 0.13)]
        sheet.blit(bk, (cx - bk.get_width() // 2, y0 + 2))
out = sys.argv[1] if len(sys.argv) > 1 else "screenshots/skins_sheet.png"
os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
pygame.image.save(sheet, out)
print("saved", out)
