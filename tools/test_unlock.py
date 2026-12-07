"""Headless check of ship unlock conditions, purchases and save compatibility."""
import json, os, shutil, sys, tempfile
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
d = tempfile.mkdtemp()
os.environ["SF2_SAVE_DIR"] = d
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame
import main as M
pygame.init(); pygame.display.set_mode((M.LW, M.LH)); M.build_sprites()
ok = True
def check(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    ok = ok and cond

# 1. old v2.1 save (4 ships, no new data) still loads
json.dump({"ver": 2, "coins": 5000, "earned": 9000, "unlocked": 20, "stars": {"NORMAL:10": 2, "NORMAL:12": 3},
           "best": {}, "ships": ["falcon", "viper", "titan", "phantom"], "ship": "titan", "upg": {}, "sound": True,
           "clears": 5, "all_clear": False, "diff": "NORMAL", "skins": ["standard", "gold"], "skin": {"titan": "gold"},
           "insane_clear": False}, open(os.path.join(d, M.SAVE_NAME), "w"))
g = M.Game()
check("v2.1 save loads, ship titan kept", g.save.d["ship"] == "titan" and g.player.key == "titan")
check("stage 12 cleared in old save -> NOVA unlocked on start", "nova" in g.save.d["ships"])
check("others still locked", all(k not in g.save.d["ships"] for k in ("aegis", "chrono", "storm", "drake", "singularity")))
# 2. conditions
sv = g.save.d
def unlocked_after(stars):
    sv["stars"].update(stars)
    g.check_ship_unlocks()
sv["stars"]["NORMAL:15"] = 1; g.check_ship_unlocks(); check("clear 15 -> AEGIS", "aegis" in sv["ships"])
sv["stars"]["NORMAL:20"] = 1; g.check_ship_unlocks(); check("clear 20 -> CHRONO", "chrono" in sv["ships"])
check("STORM needs HARD (NORMAL clear of 10 not enough)", "storm" not in sv["ships"])
sv["stars"]["HARD:10"] = 1; g.check_ship_unlocks(); check("clear 10 on HARD -> STORM", "storm" in sv["ships"])
sv["stars"]["EASY:21"] = 1; g.check_ship_unlocks(); check("clear EX-1 -> DRAKE", "drake" in sv["ships"])
check("SINGULARITY still locked", "singularity" not in sv["ships"])
sv["stars"]["NORMAL:22"] = 1; g.check_ship_unlocks(); check("clear EX-2 -> SINGULARITY", "singularity" in sv["ships"])
# 3. purchase
for k in ("nova", "aegis", "chrono", "storm", "drake", "singularity"):
    sv["ships"].remove(k)
sv["coins"] = 100
g.set_state("hangar")
for i, sh in enumerate(M.SHIPS):
    if sh["key"] == "nova":
        g.h_idx = i
g.do_action("ship_act")
check("cannot buy NOVA with 100 coins", "nova" not in sv["ships"] and sv["coins"] == 100)
sv["coins"] = 30000
g.do_action("ship_act")
check("buy NOVA for 6000", "nova" in sv["ships"] and sv["coins"] == 24000 and sv["ship"] == "nova")
for i, sh in enumerate(M.SHIPS):
    if sh["key"] == "singularity":
        g.h_idx = i
g.do_action("ship_act")
check("buy SINGULARITY for 25000? (24000 coins -> no)", "singularity" not in sv["ships"])
# 4. every ship x every skin builds, skin applies to all ships
for sh in M.SHIPS:
    for sk in M.SKINS:
        img = M.skin_ship(sh["key"], sk["key"])
        assert img.get_width() > 8
        M.skin_thrust(sh["thrust"], sk["key"])
        for b in ("pbullet", "pbullet_h", "pbullet_a", "pbullet_c", "pbullet_l", "pbullet_f", "pbullet_o"):
            assert M.skin_bullet(b, sk["key"], 0.3) in M.SPRITES
check("%d ships x %d skins render" % (len(M.SHIPS), len(M.SKINS)), True)
# 5. skills on every skill ship: use + run frames
for sh in M.SHIPS:
    g = M.Game(); g.save.d["ship"] = sh["key"]; g.save.d["ships"] = [s["key"] for s in M.SHIPS]
    g.start_stage(10); p = g.player
    if sh.get("skill"):
        p.skill_ch = 1.0; g.state = "playing"
        check("%s use_skill" % sh["key"], g.use_skill())
        keys = pygame.key.get_pressed()
        for _ in range(int(60 * (sh["skill"]["dur"] + 0.5))):
            g.firing = True
            g.update(1 / 60.0, keys)
        check("%s skill ended" % sh["key"], p.skill_t <= 0)
shutil.rmtree(d, ignore_errors=True)
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
