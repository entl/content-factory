# Voice is generated before animation starts

Sound and animation were meant to run in parallel, but shots are timed from the word timestamps of the finished voice. We generate the voice first, then run sound effects and animation in parallel against the real timings. Animating to estimated timings and re-timing afterwards was rejected because only one existing Design (v6) supports it.
