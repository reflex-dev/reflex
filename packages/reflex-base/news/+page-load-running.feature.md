`BaseStateEventProcessor` answers `State.page_load_running()` through the new `EventContext.page_load_running_impl`, from the page-load chains it already tracks to cancel them.
