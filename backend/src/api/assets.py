from starlette.staticfiles import StaticFiles

ONE_YEAR = "public, max-age=31536000, immutable"


class BuiltAssets(StaticFiles):
    """The built UI files. Their names change with their content, so a browser may keep them for good.
    A missing file raises before the header is set, so a 404 is never kept."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = ONE_YEAR
        return response
