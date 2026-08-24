Text-to-speech workflow for Manim videos
========================================

Manim renders visuals; narration is normally generated before or after the
animation render and then mixed with the video. This repository keeps TTS as an
optional workflow so the core Manim installation remains lightweight.

Recommended local model: Kokoro-82M
-----------------------------------

For offline narration, the recommended local option is Kokoro-82M through the
``kokoro-onnx`` runtime. Kokoro is small for a neural TTS model, has a permissive
model license, runs on CPU, and is suitable for short explainer voiceovers.

The helper script in this repo uses the ONNX package rather than the heavier
PyTorch package because it avoids installing a large CUDA/PyTorch stack for a
simple narration workflow.

Install optional dependencies
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Create a separate virtual environment for TTS:

.. code-block:: bash

   python -m venv .venv-tts
   . .venv-tts/bin/activate
   pip install -r requirements-tts.txt

Download/check model files
~~~~~~~~~~~~~~~~~~~~~~~~~~

By default, model files are stored outside the Git checkout at
``~/.cache/manim/kokoro-82m``. They are intentionally not committed to the
repository.

.. code-block:: bash

   python scripts/tts/kokoro_tts.py --download --check

If your environment blocks GitHub release assets or Hugging Face downloads,
download these files manually on a network that permits them and copy them to
``~/.cache/manim/kokoro-82m`` or a directory passed with ``--model-dir``:

* ``kokoro-v1.0.onnx``
* ``voices-v1.0.bin``

The script also supports mirrors:

.. code-block:: bash

   KOKORO_MODEL_URL=https://your-mirror/kokoro-v1.0.onnx \
   KOKORO_VOICES_URL=https://your-mirror/voices-v1.0.bin \
   python scripts/tts/kokoro_tts.py --download --check

Generate narration
~~~~~~~~~~~~~~~~~~

.. code-block:: bash

   python scripts/tts/kokoro_tts.py \
     --text "Brain training challenge. Watch carefully and answer before the timer runs out." \
     --voice af_heart \
     --out narration.wav

You can also pipe text or pass a text file:

.. code-block:: bash

   python scripts/tts/kokoro_tts.py --text-file script.txt --out narration.wav

Useful voice examples
~~~~~~~~~~~~~~~~~~~~~

Common English voice ids include:

* ``af_heart`` — warm feminine narration;
* ``af_sky`` — clear feminine narration;
* ``am_adam`` — masculine narration;
* ``am_michael`` — masculine narration.

Exact voice availability depends on the downloaded Kokoro voices bundle.

Mixing with Manim output
------------------------

After rendering a Manim scene, combine it with narration using FFmpeg:

.. code-block:: bash

   ffmpeg -i scene.mp4 -i narration.wav \
     -c:v copy -c:a aac -shortest final_with_voice.mp4

For Shorts-style brain-training videos, keep the narration concise and let the
visual rule cards remain readable without audio.

Troubleshooting
---------------

``Missing optional TTS dependencies``
   Activate the TTS virtual environment and install ``requirements-tts.txt``.

``model files are missing or incomplete``
   Run with ``--download`` or place ``kokoro-v1.0.onnx`` and
   ``voices-v1.0.bin`` in the model directory.

TLS/SSL EOF while downloading
   Some hosted coding environments fail on large public model downloads even
   when GitHub authentication is configured. Use a mirror, manually copy the
   two model files into ``--model-dir``, or run the helper script in an
   environment where release assets are reachable. The script disables implicit
   Hugging Face token use and does not depend on GitHub credentials.

When to use a cloud/Arena voice instead
---------------------------------------

Use Kokoro when you need offline, repeatable, local narration. Use a premium
cloud voice when you need the most natural emotional delivery, voice auditions,
or a voice style Kokoro does not provide. For final published videos, it is
worth auditioning both Kokoro and a premium voice and picking the one that best
matches the channel identity.
