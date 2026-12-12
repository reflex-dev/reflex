`AppHarness.stop()` now completes all remaining teardown steps when `driver.quit()` or another cleanup step raises, then re-raises the error (or an `ExceptionGroup` if multiple steps fail).
