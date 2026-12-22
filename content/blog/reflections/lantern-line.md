---
title: "Lantern Line"
date: 2026-12-14T12:30:00-08:00
author: "cassidy"
game: "lantern-line"
tags: ["reflection"]
---

I got really annoyed the other day with [Foundry](https://foundryvtt.com). I'd been setting up a [Lancer game](https://wirenook.net/arms-derby) to play with my friends, and it was awful! Why have a bajillion automations that are more complicated and inflexible than a regular video game, when you could just have... A video game? [I'm not the only one who's had that idea](https://wick.itch.io/lancer-tactics), but I wanted to roleplay with my friends, so the "just play a video game" camp doesn't work for me. So I tried to make something new.

Unlike several other of the game prototypes, this is my first shot at building a re-usable game engine. My goal is to create a kind of generic bunch of infrastructure that can represent the mechanics of a broad class of tactics games:
- TTRPGs like D&D 5e and Lancer
- Simultaneous play turn-based games like Frozen Cortex and Spirit Island
- Tacticsslop like XCOM

Once upon a time, back when D&D 1e was popular, computers weren't really accessible. The main goal of a dungeon master was to literally *be* a computer. Much of the mechanics were entirely designed to be easy for a dungeon master to handle and keep track of without the support of any automations, as kind of an awkward evolution out of wargaming. If you've ever read the 1e manual, you know what I'm talking about. Anyway, all of its evolutions and spinoffs in the TTRPG space never freed themselves from the shackles of their ancestors. So now, you have **MODERN ROLEPLAYING GAMES**, you know, the things you do with your friends to use your imaginations, where you spend 75% of your time waiting for someone else to take their turn! It's a genuine embarrassment, and why I gravitated away from TTRPGs and towards LARP after college.  

But still, LARPing is pretty heavily involved. As an adult, unless you make that your whole identity, it's not really feasible to pursue as a side hobby. So what's one to do?

This project is my attempt to find a middle-ground.

Lantern Line is actually a steaming pile of garbage. It's a generated slop game made by an entity that still hasn't wrapped its mind around the idea of fun and I've considered delisting it from the site at several instances. I probably **will**, eventually. But for now, it stretched a whole bunch of architectural/framework goals, so it's served its purpose enough.

The biggest technical challenges lantern-line faced are overwhelmingly in the "simultaneous turn UI/UX" category. That's to be expected, that kind of gameplay is extremely uncommon in pretty much every medium. I'm actually thinking of radically overhauling a couple of things to make the UI look better... But before I do, I want to contract a designer to help actually build a UI, since Claude's good for pretty much nothing in that regard.

I'm entertaining the idea of moving away from "four actions per turn" to "one move, one action" per turn to speed things up. We'll see.

I also need a better demo than this Lantern Line stuff. Maybe a submarine game.

I'm reminded of the incredible UX overhaul something I saw on Twitter did today... Rewind Tape's dramatic [before](https://fxtwitter.com/ichika_czn/status/2116744490425934005) / [after](https://fxtwitter.com/ichika_czn/status/2132115432505323747) glow-up radicalized me into believing I must put tremendously more effort into frontend and stop being so afraid of diffusion. Going from a classical JRPG format to an extremely stylized comic-book panel look. That would be great for scene transitions. Maybe I should generate some Crimson Harbor reference assets, but I think Cor wants to do that, so Ill just come up with something new.

Yeah, that'll be my project tonight. Alright! Thanks for reading my proverbial diary, I guess.
