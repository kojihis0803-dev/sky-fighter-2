import os, sys, math
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame
pygame.init()
pygame.display.set_mode((10, 10))
import main as m
m.build_sprites()

def grad(w, h, top, bot):
    return m._gradient(top, bot, w, h)

def icon(size):
    s = grad(512, 512, (20, 40, 110), (230, 110, 50))
    for i in range(40):
        pygame.draw.circle(s, (255, 255, 255), ((i * 97) % 512, (i * 53) % 300), 2)
    pygame.draw.circle(s, (255, 200, 90), (256, 380), 150)
    pygame.draw.circle(s, (255, 230, 150), (256, 380), 120)
    jet = pygame.transform.smoothscale(m.SPRITES["falcon"], (252, 294))
    s.blit(jet, (60, 120))
    f = pygame.font.Font(None, 330)
    for dx, dy, c in ((8, 8, (80, 10, 10)), (-4, 0, (200, 40, 20)), (4, 0, (200, 40, 20)), (0, -4, (200, 40, 20)), (0, 4, (200, 40, 20))):
        img = f.render("2", True, c)
        s.blit(img, (300 + dx, 150 + dy))
    s.blit(f.render("2", True, (255, 215, 60)), (300, 150))
    out = pygame.Surface((512, 512), pygame.SRCALPHA)
    mask = pygame.Surface((512, 512), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, 512, 512), border_radius=96)
    out.blit(s, (0, 0))
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return pygame.transform.smoothscale(out, (size, size))

pygame.image.save(icon(512), "icon_512.png")
pygame.image.save(icon(192), "icon.png")
ps = grad(720, 1280, (15, 30, 80), (220, 110, 60))
lg = icon(360)
ps.blit(lg, (180, 380))
f = pygame.font.Font(None, 110)
img = f.render("SKY FIGHTER 2", True, (255, 245, 210))
ps.blit(img, (360 - img.get_width() // 2, 800))
f2 = pygame.font.Font(None, 50)
img = f2.render("LOADING...", True, (230, 230, 240))
ps.blit(img, (360 - img.get_width() // 2, 930))
pygame.image.save(ps, "presplash.png")
print("assets ok")
