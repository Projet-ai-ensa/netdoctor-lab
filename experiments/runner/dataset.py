def is_eligible_for_dataset(manifest):
    """
    Only accepted real runs can enter the real experiment dataset.
    """

    if not isinstance(manifest, dict):
        raise TypeError("manifest must be a dictionary")

    return (
        manifest.get("mode") == "real"
        and manifest.get("status") == "accepted"
    )