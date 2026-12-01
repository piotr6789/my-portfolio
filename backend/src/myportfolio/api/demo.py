"""Demo-mode API (registered only when ``DEMO_MODE`` is on)."""

from fastapi import APIRouter, Request

from myportfolio.demo.summary import summarize

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/summary")
async def demo_summary(request: Request) -> dict[str, object]:
    """Overview of the synthetic ledger: accounts, entry counts, positions and cash."""
    return summarize(request.app.state.demo)
