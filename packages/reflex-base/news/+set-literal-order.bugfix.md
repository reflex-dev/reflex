Set literals holding mixed value types now compile in a stable order, and a set mixing a string enum with plain strings (`{LogLevel.DEBUG, "custom"}`) no longer fails to compile.
