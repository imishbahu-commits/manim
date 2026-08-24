HyperFrames-inspired motion skills for premium explainers
========================================================

This guide adapts motion-design lessons from the Apache-2.0 licensed
`HyperFrames <https://github.com/heygen-com/hyperframes>`_ agent skills and
maps them to Manim scenes. It is intended for short explanatory videos,
especially brain-training challenge videos where the viewer must understand a
mini-game quickly, watch a demo, play, and receive a satisfying reveal.

The goal is not to make Manim behave like HyperFrames. HyperFrames renders
HTML/CSS/JavaScript timelines; Manim renders Python-driven vector animation.
The useful transfer is the *motion thinking*: deterministic choreography,
clear shot blueprints, premium typography, camera-motivated movement, and
verification before rendering.

Why this matters for brain-training videos
------------------------------------------

Brain-training shorts live or die by clarity and retention. A good challenge
video needs four jobs to happen in seconds:

* stop the scroll with a visual hook;
* teach the rule without a long explanation;
* run the challenge with a visible timer;
* reveal the answer in a way that feels fair and replayable.

HyperFrames' skills are useful because they organize motion as reusable
patterns. In Manim, these become scene recipes: title beats, rule cards,
animated demos, focus markers, timers, answer reveals, score cards, and looped
endings.

Core motion doctrine
--------------------

Use these rules before writing animation code.

Deterministic motion
~~~~~~~~~~~~~~~~~~~~

A rendered educational video should be reproducible. Avoid uncontrolled random
motion. If particles, distractors, or object positions need randomness, seed it
from the challenge level or use index-derived values.

.. code-block:: python

   import random

   rng = random.Random(7)  # level id, challenge id, or fixed seed
   offsets = [(rng.uniform(-3, 3), rng.uniform(-5, 5)) for _ in range(20)]

Explicit states
~~~~~~~~~~~~~~~

Design each beat so the viewer can tell what changed. Prefer explicit
``move_to``, ``scale``, ``set_color``, ``set_opacity``, and ``Transform`` calls
over vague chained movement. A reveal should have a clear before and after.

Transform-first choreography
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

HyperFrames forbids layout-property tweens such as ``width`` and ``height`` in
many cases and prefers transforms. The Manim equivalent is: create the final
object or container, then animate scale, position, color, stroke, fill, opacity,
or path drawing. Do not constantly rebuild layouts when a transform or mask
will communicate the same idea more smoothly.

Capped staggers
~~~~~~~~~~~~~~~

Staggers make content feel premium, but long stagger waves waste retention.
For short videos, group arrivals should usually finish in about half a second.
If 10 objects appear, use about ``lag_ratio=0.04`` or shorter; if 30 objects
appear, batch them into clusters.

.. code-block:: python

   self.play(
       LaggedStart(*(FadeIn(dot, scale=0.7) for dot in dots), lag_ratio=0.035),
       run_time=0.7,
   )

No dead zones
~~~~~~~~~~~~~

Every 1--2 seconds, something should change: text, camera scale, timer, object
highlight, sound cue marker, or layout emphasis. In a challenge video, silence
and static waiting feel like permission to swipe away. If the viewer needs time
to think, animate the timer, a progress ring, subtle ambient glow, or small
motion on distractors.

One promise per shot
~~~~~~~~~~~~~~~~~~~~

Each shot should communicate one job:

* "remember these shapes";
* "count only red dots";
* "watch the demo";
* "answer before time runs out";
* "here is why the answer is triangle".

Do not mix rule teaching, challenge play, and score explanation on the same
visual beat unless the scene is deliberately split into clear zones.

Motion vocabulary mapped to Manim
---------------------------------

The following vocabulary is adapted from HyperFrames' animation skill names and
converted into Manim-friendly use cases.

Typography and hooks
~~~~~~~~~~~~~~~~~~~~

``kinetic-type-beats``
   Full-screen words arrive on beats. Use for hooks such as "Your brain has 5
   seconds" or "Only count the red dots".

``typewriter-reveal``
   Text appears as if typed. Use for rule setup, prompt entry, or a fake game
   command such as ``START MEMORY TEST``.

``gradient-text-sweep``
   A highlight travels through important words. In Manim, approximate with a
   colored duplicate text, a moving rectangle mask, or successive word color
   changes.

``chromatic-glitch``
   Brief RGB split or jitter for a pattern interrupt. Use sparingly: one short
   glitch on the hook is enough.

``waterfall-entry``
   Words or objects whip in from below in a cascade. Use for answer choices or
   score tiers.

``spring-pop-entrance``
   An object scales from small to full size with overshoot. Use for the correct
   answer badge, "Level 2", or a game-start button.

Data, timers, and score
~~~~~~~~~~~~~~~~~~~~~~~

``counting-dynamic-scale``
   A number grows while counting. Use for score, streak count, or "5 seconds".

``stat-bars-and-fills``
   Bars, rings, and fills animate progress. Use for countdown bars, difficulty
   meter, or final focus score.

``chart-scrub-readout``
   A playhead moves across a chart. Use when explaining progress across levels,
   or when showing how the viewer's attention is being tested over time.

Camera and focus
~~~~~~~~~~~~~~~~

``coordinate-target-zoom``
   Zoom into the exact object the viewer must inspect. In Manim, use
   ``MovingCameraScene`` or group scaling around a point.

``multi-phase-camera``
   Pull back, focus, and push in across multiple beats. Use for premium game
   demos: start close on one object, reveal the full board, then push into the
   answer.

``depth-of-field-blur``
   Blur or dim irrelevant objects while the target stays sharp. In Manim,
   approximate by reducing opacity and color saturation of non-target objects.

``3d-camera-flight``
   A cinematic travel through a 3D-like space. Use only for intros, level
   transitions, or premium explainers; avoid overusing it during actual puzzle
   play.

Game layout and interaction
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``grid-card-assemble``
   Cards self-assemble into a grid. Use for memory tiles, answer options, odd
   one out boards, and rule examples.

``constellation-hub``
   Nodes orbit or connect around a central idea. Use for "focus on the center"
   or attention-filter challenges.

``cursor-ui-demo``
   A cursor clicks, drags, or selects UI. Use for "how to play" demos: cursor
   clicks the correct red dot, drags an answer, or taps A/B/C.

``panel-edit-live-sync``
   A control changes while the target updates at the same time. Use for
   explaining settings such as difficulty, speed, or number of distractors.

``comparison-split``
   Two options enter from opposite sides and hold. Use for A/B answers, before
   vs after, wrong vs correct reasoning.

``ai-tracking-box``
   A target box follows an object. Use for attention challenges where a small
   marker tracks the object the viewer should follow.

Transitions and payoffs
~~~~~~~~~~~~~~~~~~~~~~~

``scale-swap-transition``
   One element shrinks out while another pops in at the same center. Use to
   switch from rule to challenge or from challenge to answer.

``reactive-displacement``
   Incoming object physically pushes old content away. Use for energetic
   answer reveals.

``card-morph-anchor``
   A container keeps the same center but morphs surface style. Use to turn a
   question card into an answer card.

``particle-burst``
   Deterministic confetti or dots burst at the correct answer. Use only on
   success moments, not every transition.

``ambient-glow-bloom``
   Subtle glow behind the hero element. Use during thinking time so the frame
   feels alive without distracting from the puzzle.

Blueprints for challenge videos
-------------------------------

These are complete shot shapes that can be reused across videos.

Hook: kinetic type beat
~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Stop the scroll and make the challenge irresistible.

Timing
   0.0--2.0 seconds.

Manim recipe
   Large text slams in, accent word changes color, small timer icon pulses.

Example copy
   ``Your brain has 5 seconds.``

Recommended motion
   ``spring-pop-entrance`` + ``gradient-text-sweep`` + short camera push.

Rule card: typewriter demo
~~~~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Explain the task in one sentence.

Timing
   2.0--5.0 seconds.

Manim recipe
   Type or reveal ``Remember the order`` while shapes ghost in behind it.

Example copy
   ``Watch the shapes. Then answer: which was third?``

Recommended motion
   ``typewriter-reveal`` + dimmed preview objects.

How-to-play demo: cursor UI demo
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Show the viewer exactly how to respond before the real challenge.

Timing
   5.0--8.0 seconds, optional for harder games.

Manim recipe
   A cursor or hand icon taps the sample answer. The correct item glows.

Example copy
   ``Example: if star appears third, tap star.``

Recommended motion
   ``cursor-ui-demo`` + ``ai-tracking-box`` + ``press-release-spring``.

Challenge board: grid assemble
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Present the actual puzzle.

Timing
   8.0--16.0 seconds.

Manim recipe
   Shapes/cards appear one by one or assemble into a board. Distractors move
   subtly. The task remains visible at the top.

Recommended motion
   ``grid-card-assemble`` + capped stagger + ambient glow.

Thinking timer: stat fill
~~~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Create tension while giving enough time to answer.

Timing
   16.0--21.0 seconds.

Manim recipe
   A progress ring drains or bar shrinks. Numbers tick down. The question card
   stays stable.

Recommended motion
   ``stat-bars-and-fills`` + ``counting-dynamic-scale``.

Answer reveal: card morph
~~~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Make the correct answer feel earned.

Timing
   21.0--25.0 seconds.

Manim recipe
   The question card morphs into an answer card. Correct object scales up,
   wrong choices dim, a small explanation appears.

Recommended motion
   ``card-morph-anchor`` + ``spring-pop-entrance`` + optional
   ``particle-burst``.

Score and loop: titlecard reveal
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Purpose
   Trigger comments and replay.

Timing
   25.0--32.0 seconds.

Manim recipe
   Score tiers appear, then the final line asks the viewer to try the next
   level. Last frame visually matches the first frame so the short loops.

Example copy
   ``Got it? Comment 1/1. Ready for Level 2?``

Recommended motion
   ``titlecard-reveal`` + ``scale-swap-transition`` back toward the hook look.

Brain-training video structure
-------------------------------

Use this production structure for every challenge before writing code.

.. code-block:: text

   Video Title:
   Cognitive Skill:
   Difficulty:
   Total Duration:
   Viewer Task:

   Hook:
   Rule:
   Demo:
   Challenge Content:
   Timer:
   Correct Answer:
   Reveal Explanation:
   Score Prompt:
   Loop Ending:

   Motion Blueprint:
   - Hook:
   - Rule:
   - Challenge:
   - Timer:
   - Reveal:
   - Score:

   Flaw Check:
   - Is the task clear in one sentence?
   - Is the first meaningful visual visible at second 0?
   - Are all answer options readable on a phone?
   - Is the difficulty fair?
   - Does the answer reveal explain why?
   - Does the ending invite comment or replay?

Manim implementation pattern
----------------------------

A simple vertical scene can be built as a sequence of named beat methods.

.. code-block:: python

   from manimlib import *


   class BrainChallengeScene(Scene):
       CONFIG = {
           "camera_config": {
               "pixel_width": 1080,
               "pixel_height": 1920,
               "frame_width": 9,
               "frame_height": 16,
           }
       }

       def construct(self):
           self.show_hook()
           self.show_rule()
           self.run_challenge()
           self.show_timer()
           self.reveal_answer()
           self.show_score_loop()

       def show_hook(self):
           title = Text("YOUR BRAIN HAS 5 SECONDS", font_size=64)
           title.set_color_by_gradient(YELLOW, WHITE)
           self.play(GrowFromCenter(title), run_time=0.35)
           self.play(title.animate.scale(1.06), rate_func=there_and_back, run_time=0.45)
           self.wait(0.2)
           self.play(FadeOut(title, scale=0.9), run_time=0.25)

       def show_rule(self):
           rule = Text("Remember the order", font_size=56)
           sub = Text("Then answer: which was third?", font_size=34)
           group = VGroup(rule, sub).arrange(DOWN, buff=0.35)
           self.play(Write(rule), run_time=0.7)
           self.play(FadeIn(sub, shift=UP * 0.2), run_time=0.35)
           self.wait(0.4)
           self.play(FadeOut(group), run_time=0.25)

       def run_challenge(self):
           shapes = VGroup(
               Circle().set_color(BLUE),
               Star().set_color(YELLOW),
               Triangle().set_color(GREEN),
               Square().set_color(RED),
               RegularPolygon(5).set_color(PURPLE),
           )
           shapes.arrange(RIGHT, buff=0.45).scale(0.7)
           for shape in shapes:
               self.play(FadeIn(shape, scale=0.6), run_time=0.35)
               self.wait(0.25)
           self.wait(0.4)
           self.play(shapes.animate.shift(UP * 1.2).set_opacity(0.25), run_time=0.4)
           self.question = Text("Which shape was 3rd?", font_size=54).shift(DOWN * 0.2)
           self.add(self.question)

       def show_timer(self):
           for n in [5, 4, 3, 2, 1]:
               number = Text(str(n), font_size=96).to_edge(DOWN, buff=1.0)
               self.play(GrowFromCenter(number), run_time=0.12)
               self.wait(0.45)
               self.play(FadeOut(number, scale=0.6), run_time=0.12)

       def reveal_answer(self):
           answer = Text("Answer: TRIANGLE", font_size=60).set_color(GREEN)
           answer.shift(DOWN * 0.2)
           self.play(ReplacementTransform(self.question, answer), run_time=0.45)
           self.play(answer.animate.scale(1.08), rate_func=there_and_back, run_time=0.35)
           self.wait(0.7)
           self.play(FadeOut(answer), run_time=0.25)

       def show_score_loop(self):
           score = Text("Got it? Comment 1/1", font_size=52)
           next_level = Text("Ready for Level 2?", font_size=44).next_to(score, DOWN, buff=0.4)
           group = VGroup(score, next_level)
           self.play(LaggedStart(FadeIn(score), FadeIn(next_level), lag_ratio=0.25))
           self.wait(1.0)

Quality checklist
-----------------

Before rendering, inspect the video with this checklist.

Hook quality
~~~~~~~~~~~~

* The first frame already contains the challenge promise.
* There is no logo intro, greeting, or empty setup.
* The viewer knows why to keep watching by second 2.

Game clarity
~~~~~~~~~~~~

* The task can be understood without audio.
* The rule is visible long enough to read.
* The challenge contains exactly one main question.
* The timer is visible but does not cover the puzzle.

Motion quality
~~~~~~~~~~~~~~

* Movement has a reason: reveal, focus, urgency, or payoff.
* Staggers finish quickly.
* No long static period appears without timer or ambient motion.
* The correct answer receives the strongest motion accent.

Mobile readability
~~~~~~~~~~~~~~~~~~

* Main text is large and centered in the safe area.
* Important shapes have strong contrast.
* Tiny differences are not required unless the video is explicitly an
  odd-one-out challenge.

Replay and engagement
~~~~~~~~~~~~~~~~~~~~~

* The ending invites a specific comment: score, answer, or level request.
* The final frame can loop back into the first frame.
* The answer reveal is fair enough that viewers trust the series.

Suggested reusable Manim modules
--------------------------------

For a production brain-training series, avoid writing every short as one long
``construct`` method. Build reusable components:

.. code-block:: text

   brain_training/
     specs/
       memory_level_01.json
       attention_level_01.json
     components/
       hook.py
       timer.py
       cards.py
       cursor.py
       answer_reveal.py
       score.py
     scenes/
       memory_order.py
       attention_count.py
       odd_one_out.py

Recommended component responsibilities:

``HookCard``
   Kinetic title beat, accent words, and first-frame promise.

``RuleCard``
   One-sentence task instruction with optional mini demo.

``ChallengeBoard``
   Shapes, symbols, distractors, and deterministic positioning.

``FocusMarker``
   Tracking boxes, highlights, rings, or arrows.

``CountdownTimer``
   Progress bars, rings, numeric countdown, and urgency color changes.

``AnswerReveal``
   Correct-answer spotlight, wrong-answer dimming, short explanation.

``ScoreLoop``
   Score tier, comment prompt, and loop-ready final frame.

Attribution
-----------

The motion vocabulary and blueprint framing in this guide are adapted from the
HyperFrames skills distributed in the ``heygen-com/hyperframes`` repository,
licensed under Apache License 2.0. This document re-expresses those ideas for
Manim and does not add HyperFrames as a runtime dependency.
