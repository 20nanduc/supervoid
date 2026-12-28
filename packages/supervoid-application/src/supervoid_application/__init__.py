"""Local development candidate; importing does not authorize assessments."""
__all__ = ["BoundObservedGraph", "NativeInvocationNotStarted"]


def __getattr__(name):
    """Load native-binding dependencies only when the binding is requested."""
    if name in __all__:
        from .binding import BoundObservedGraph, NativeInvocationNotStarted
        return {"BoundObservedGraph": BoundObservedGraph,
                "NativeInvocationNotStarted": NativeInvocationNotStarted}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
