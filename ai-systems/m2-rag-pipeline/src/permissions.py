"""
Permission-aware retrieval filtering.

Tags chunks with access-control labels and filters retrieval results
based on user roles / group memberships.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PermissionTag:
    """A label applied to a document chunk for access control."""

    domain: str  # e.g. "role", "group", "clearance"
    value: str   # e.g. "admin", "engineering", "confidential"


@dataclass
class ChunkPermissions:
    """Maps document indices to required permission tags."""

    tags: dict[int, list[PermissionTag]] = field(default_factory=dict)

    def add(self, doc_index: int, *tags: PermissionTag) -> None:
        """Assign permission tags to a document index."""
        if doc_index not in self.tags:
            self.tags[doc_index] = []
        for tag in tags:
            if tag not in self.tags[doc_index]:
                self.tags[doc_index].append(tag)

    def required_tags(self, doc_index: int) -> list[PermissionTag]:
        """Get all tags required to access a document."""
        return self.tags.get(doc_index, [])


@dataclass
class UserPermissions:
    """Permissions held by a user."""

    tags: set[PermissionTag] = field(default_factory=set)

    @classmethod
    def from_dict(cls, data: dict[str, list[str]]) -> UserPermissions:
        """Build from a dict like {"role": ["admin"], "group": ["eng"]}."""
        tags: set[PermissionTag] = set()
        for domain, values in data.items():
            for value in values:
                tags.add(PermissionTag(domain=domain, value=value))
        return cls(tags=tags)

    def add(self, *tags: PermissionTag) -> None:
        for tag in tags:
            self.tags.add(tag)


@dataclass
class PermissionFilter:
    """Filters retrieved document indices by user permissions."""

    chunk_permissions: ChunkPermissions = field(default_factory=ChunkPermissions)

    def filter(
        self,
        doc_indices: list[int],
        user: UserPermissions,
    ) -> list[int]:
        """Return only doc_indices the user is permitted to access.

        A document is accessible if the user has ALL tags required
        by that document (AND policy within a document).
        Documents with no tags are accessible to everyone.
        """
        result: list[int] = []
        for idx in doc_indices:
            required = self.chunk_permissions.required_tags(idx)
            if not required:
                result.append(idx)
            else:
                if all(tag in user.tags for tag in required):
                    result.append(idx)
        return result

    def filter_with_reason(
        self,
        doc_indices: list[int],
        user: UserPermissions,
    ) -> list[tuple[int, bool, list[PermissionTag]]]:
        """Like filter but returns (index, allowed, missing_tags)."""
        result: list[tuple[int, bool, list[PermissionTag]]] = []
        for idx in doc_indices:
            required = self.chunk_permissions.required_tags(idx)
            if not required:
                result.append((idx, True, []))
            else:
                missing = [t for t in required if t not in user.tags]
                result.append((idx, not bool(missing), missing))
        return result