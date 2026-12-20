"""Hansville historical facility and explicit component experiments."""
from backend.phase3.model import Facility
from backend.phase3.topology import hansville_graph
from backend.phase4.service import Phase4API
from backend.phase4.storage import OperationsStore
from .archive import Archive, SITE
from .experiments import Adapter


def hansville(path, *, members, policy, catalog, **options):
    """Opt-in local archive, with explicit membership, policy, and trusted recipes."""
    archive = Archive()
    site = Facility(SITE, 'ARCHIVE', (), tuple(members), policy)
    if policy.recovery:
        raise ValueError('no site recovery configuration')
    store = OperationsStore(path, site, hansville_graph(archive.site), (), **options)
    try:
        if store.hansville_matrix.entries_by_id != archive.matrix.entries_by_id:
            raise ValueError('archive matrix mismatch')
        return Phase4API(store, archive_adapter=Adapter(archive, catalog))
    except BaseException:
        store.close()
        raise
