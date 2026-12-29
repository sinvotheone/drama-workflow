import sqlite3


def list_channels(db: sqlite3.Connection):
    rows = db.execute("""
        SELECT c.id, c.name, c.kind, c.protocol_id, c.base_url, c.max_reference_images, (c.api_key != '') AS has_api_key, m.model
        FROM model_channels c
        LEFT JOIN model_channel_models m ON m.channel_id = c.id
        WHERE c.kind IN ('image', 'video')
        ORDER BY c.id, m.position
    """)
    channels = {}
    for row in rows:
        fields = dict(row)
        model = fields.pop("model")
        channel = channels.setdefault(row["id"], {**fields, "models": []})
        if model is not None:
            channel["models"].append(model)
    return list(channels.values())


def get_connection_settings(db: sqlite3.Connection, channel_id: int) -> sqlite3.Row | None:
    return db.execute(
        "SELECT kind, protocol_id, base_url, api_key FROM model_channels WHERE id = ? AND kind IN ('image', 'video')",
        (channel_id,),
    ).fetchone()


def _replace_models(db: sqlite3.Connection, channel_id: int, models: list[str]) -> None:
    db.execute("DELETE FROM model_channel_models WHERE channel_id = ?", (channel_id,))
    db.executemany(
        "INSERT INTO model_channel_models (channel_id, model, position) VALUES (?, ?, ?)",
        [(channel_id, model, position) for position, model in enumerate(models)],
    )


def create_channel(db: sqlite3.Connection, *, name: str, kind: str, base_url: str,
                   models: list[str], api_key: str, protocol_id: str | None, max_reference_images: int | None):
    with db:
        row = db.execute("""
            INSERT INTO model_channels (name, kind, base_url, api_key, protocol_id, max_reference_images) VALUES (?, ?, ?, ?, ?, COALESCE(?, 4))
            RETURNING id, name, kind, protocol_id, base_url, max_reference_images, (api_key != '') AS has_api_key
        """, (name, kind, base_url, api_key, protocol_id, max_reference_images)).fetchone()
        _replace_models(db, row["id"], models)
    return {**dict(row), "models": models}


def update_channel(db: sqlite3.Connection, channel_id: int, *, name: str, kind: str,
                   base_url: str, models: list[str], api_key: str, protocol_id: str | None, max_reference_images: int | None):
    with db:
        row = db.execute("""
            UPDATE model_channels
            SET name = ?, kind = ?, base_url = ?, api_key = COALESCE(NULLIF(?, ''), api_key), protocol_id = ?,
                max_reference_images = COALESCE(?, max_reference_images)
            WHERE id = ? AND kind IN ('image', 'video')
            RETURNING id, name, kind, protocol_id, base_url, max_reference_images, (api_key != '') AS has_api_key
        """, (name, kind, base_url, api_key, protocol_id, max_reference_images, channel_id)).fetchone()
        if row is None:
            return None
        _replace_models(db, channel_id, models)
    return {**dict(row), "models": models}


def delete_channel(db: sqlite3.Connection, channel_id: int) -> bool:
    with db:
        result = db.execute("DELETE FROM model_channels WHERE id = ? AND kind IN ('image', 'video')", (channel_id,))
    return result.rowcount > 0
