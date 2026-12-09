/*
 * PyObject for headers that only declare functions and fields with PyObject pointers: Python's own
 * declaration (pytypedefs.h), so that such a header does not include Python.h. Python.h must be
 * included before every system header in a file, so it is included only by the files that use the
 * Python API, first (see "Python.h first" in od-fs/Docs/Development/Coding style.md).
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_PYOBJECT_H
#define FSAPP_PYOBJECT_H

typedef struct _object PyObject;

#endif /* FSAPP_PYOBJECT_H */
