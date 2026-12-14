from pipeline.pipeline_extractor import ContentExtractorCoordinator
from pathlib import Path

ch_dir = Path("manga/milf-exchange-plan/chapter_01")
coord = ContentExtractorCoordinator(ch_dir)
data = coord.run(force_regenerate=True)
frames = data.get("frames", [])
spoken = sum(1 for f in frames if not f.get("is_silent"))
print(f"\n==========================================")
print(f"Extraction Complete! Spoken panels: {spoken} / {len(frames)}")
for f in frames:
    if f.get("frame_id") in ["frame_051", "frame_052", "frame_053", "frame_074"]:
        print(f"[{f.get('frame_id')}] Spoken: {not f.get('is_silent')} | Dialogue: {f.get('dialogue')}")
