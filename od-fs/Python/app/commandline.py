# Options whose value can be the next argument (--base-dir PATH), as fs/uae/init.cpp reads them.
OPTIONS_WITH_VALUE = ("--base-dir",)


def file_argument(argv: list[str]) -> str | None:
    """The file given on the command line (argv with the program name first): the last argument
    that is neither an option (--name, --name=value) nor the value of one, or None."""
    file = None
    args = iter(argv[1:])
    for arg in args:
        if arg in OPTIONS_WITH_VALUE:
            next(args, None)
        elif not arg.startswith("--"):
            file = arg
    return file
