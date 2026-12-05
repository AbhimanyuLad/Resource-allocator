from django.conf import settings


def asset_version(request):
    """Expose the static asset version to every template.

    Bump ``ASSET_VERSION`` in settings (or the environment) whenever the
    frontend changes so browsers fetch the new modules instead of reusing a
    cached player.
    """
    return {"asset_version": settings.ASSET_VERSION}
