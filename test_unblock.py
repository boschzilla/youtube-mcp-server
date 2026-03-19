"""Quick test to check if YouTube subtitle downloads are unblocked."""
import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from youtube_mcp.server import youtube_transcript
import asyncio

async def main():
    try:
        result = await youtube_transcript("TY8D8MCFFqY", language="en", with_timestamps=False)
        print("UNBLOCKED - transcript API working again!")
        print(result[:200])
    except Exception as e:
        name = type(e).__name__
        if "IpBlocked" in name or "429" in str(e):
            print(f"STILL BLOCKED ({name})")
        else:
            print(f"Different error: {name}: {e}")

asyncio.run(main())
