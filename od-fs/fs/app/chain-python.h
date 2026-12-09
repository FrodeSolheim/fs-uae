/*
 * _fsapp_chain: the Python binding of fsapp's chain builder and set call (fs/app/chain.h), for
 * loaders of preset formats written in Python. Typing stubs: Python/_fsapp_chain.pyi.
 *
 * Copyright (c) 2026 Frode Solheim
 */

#ifndef FSAPP_CHAIN_PYTHON_H
#define FSAPP_CHAIN_PYTHON_H

#ifdef __cplusplus
extern "C" {
#endif

// Registers the _fsapp_chain module. Call before Python is initialised.
void fsapp_chain_python_init(void);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_CHAIN_PYTHON_H */
