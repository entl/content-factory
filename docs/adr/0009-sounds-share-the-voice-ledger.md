# Bought sounds share the voice ledger

Sound effects bought from ElevenLabs are recorded in `voice/usage.jsonl`, under
the voice lock, with the episode they were bought for. They spend the same
monthly credits as the voice, and one file and one lock keep that limit true
across restarts without a table or a migration. The database copy of the ledger
gets them like any other request.

The price of a sound is documented but unconfirmed, and no cost header is
documented, so twice the documented price is reserved and counted. About half as
many sounds fit a limit until a real request corrects the constant.

A request with an unknown outcome is approved by its request ID, voice and sound
alike: an approval covers the requests it was asked about and no later one.

There is no Mixkit download. Freesound has an API that reports the licence of
each sound, so CC0 can be checked in code; Mixkit sounds are added to the
library by hand.
