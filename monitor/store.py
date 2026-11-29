from radio_store import open_store, transaction


def open_monitor_store(path, *, readonly=False):
    return open_store(path, readonly=readonly)


def monitor_write(path):
    return transaction(open_monitor_store, path, write=True)


def monitor_read_snapshot(path):
    return transaction(open_monitor_store, path, write=False)
