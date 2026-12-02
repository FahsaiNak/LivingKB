"""Stable interpretation identity; URLs and machine paths are provenance only."""
import json

from agents.common.handoff import sha256


def mapping_id(artifact):
    source = artifact.get('source') or {}
    location = source.get('location') or {}
    return sha256(json.dumps({
        'sha256': artifact['sha256'].removeprefix('sha256:'),
        'sheet': location.get('sheet'),
        'header_row': location.get('row_offset', 0) + 1,
        'columns': source.get('columns') or {},
    }, sort_keys=True).encode())
