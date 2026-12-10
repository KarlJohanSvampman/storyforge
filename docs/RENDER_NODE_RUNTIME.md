# Standalone Render Node runtime

The `render-node/` package is a separately installed Python worker. It enrolls with the StoryForge API, persists the one-time Node credential locally, advertises its model/capability inventory, claims compatible scene jobs, verifies the immutable manifest checksum, starts execution, renews its lease, and submits a structured result or failure.

Model integrations are plugins implementing the small adapter contract documented in `render-node/README.md`. This keeps provider SDKs, GPU runtimes, and model-specific code out of the StoryForge backend and the generic Node protocol. The built-in mock adapter is for protocol testing only.

A real adapter must retrieve the exact referenced inputs and character/environment versions in the manifest, verify their checksums, render the complete scene, upload the finished artifact to durable storage, and return a stable artifact URI plus checksum and media metadata. The current backend accepts result JSON but does not yet promote it into a first-class rendered-scene asset; that is the next integration milestone.

Each process currently executes one job at a time. Backend Node capacity is already configurable and defaults to one. The runtime can be extended to a bounded worker pool without changing the API contract.
