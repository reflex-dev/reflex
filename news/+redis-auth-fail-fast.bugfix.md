Redis authentication and authorization errors, such as a wrong password, are raised at once instead of being retried with the backoff that connection errors get.
