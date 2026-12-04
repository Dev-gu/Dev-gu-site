# Island Survival Roguelike

*This repository has no README yet, so this summary was written from the game itself.*

**[Play Island Survival in your browser](https://dev-gu.github.io/Island-Survival-Roguelike/)**

One island. One raft. Every run reshuffles the shore, the storms and the things that come out of the trees.

A procedurally generated island survival roguelike built with plain ES modules and HTML5 Canvas, with no build step. Gather resources, craft tools and weapons, build shelter and survive the night.

## What's in it
- **Seeded islands:** every run generates a new island from a seed you can type in and share.
- **Survival vitals:** health, hunger, thirst, stamina, warmth and wetness. Shelter stabilises temperature and rain carries the chill.
- **Day and night:** a full clock with weather. Night brings waves of enemies out of the trees.
- **Crafting and building:** 39 recipes, 19 weapons across tiers with ammo and repairs, and a build menu for shelter.
- **Perks and progression:** 30 perks, plus Survivor Pearls that unlock starting kits (the Botanist, the Shipwright, the Berserker).
- **Escape:** build the raft and leave.

## Controls
- **Move:** WASD / arrow keys, hold to sprint
- **Attack / interact:** mouse
- **Build menu:** B
- **Mute:** M
- **Pause:** Esc

## Run it locally
ES modules don't load from `file://`, so serve the folder:

```bash
python -m http.server 8000
```
