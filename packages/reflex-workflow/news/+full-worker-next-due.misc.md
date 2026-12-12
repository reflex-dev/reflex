With telemetry on, a worker running all the steps it may refreshes the `reflex.workflow.next_due` gauge once per `poll_interval`, so work that arrives while its steps run still reads as due.
