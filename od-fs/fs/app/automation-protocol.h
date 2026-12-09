/*
 * The automation channel's protocol (see fs/app/automation.h): splitting the input into lines,
 * parsing and checking requests, and making replies, with cJSON. Pure (no SDL, threads or other
 * modules, only cJSON and the C++ standard library), so that its tests (od-fs/tests/fsapp) can
 * compile it alone with cJSON.
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef FSAPP_AUTOMATION_PROTOCOL_H
#define FSAPP_AUTOMATION_PROTOCOL_H

#include <cjson/cJSON.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// The longest request line, in bytes, without its newline.
#define FSAPP_AUTOMATION_PROTOCOL_MAX_LINE_BYTES (64 * 1024)

// ------------------------------------------------------------------------------------------------
// Lines: the input, split into lines as it comes in.

typedef struct fsapp_automation_protocol_lines fsapp_automation_protocol_lines_t;

// Creates a line splitter whose lines are at most max_bytes long (without the newline).
fsapp_automation_protocol_lines_t *fsapp_automation_protocol_create_lines(size_t max_bytes);

void fsapp_automation_protocol_destroy_lines(fsapp_automation_protocol_lines_t *lines);

// Adds input as it was read (any number of bytes, which may end in the middle of a line).
void fsapp_automation_protocol_add_input(fsapp_automation_protocol_lines_t *lines, const char *data,
                                         size_t size);

// The input has ended: a last line without a newline becomes a line.
void fsapp_automation_protocol_end_input(fsapp_automation_protocol_lines_t *lines);

// Takes the next whole line, in order: returns false when there is none yet. *line is the line
// without its newline (and without a carriage return before it), valid until the next call;
// *line_number counts the lines from 1. A line longer than the limit is given as *too_long, with an
// empty *line, once its newline has come (the rest of it is skipped).
bool fsapp_automation_protocol_take_line(fsapp_automation_protocol_lines_t *lines,
                                         const char **line, int *line_number, bool *too_long);

// ------------------------------------------------------------------------------------------------
// Requests.

typedef enum fsapp_automation_protocol_parsed_kind {
    // A blank line or a comment (# first): nothing to do.
    FSAPP_AUTOMATION_PROTOCOL_IGNORED,
    // A request, to be checked against its command's fields and handled.
    FSAPP_AUTOMATION_PROTOCOL_REQUEST,
    // Not a request: an err reply with the error.
    FSAPP_AUTOMATION_PROTOCOL_ERROR,
} fsapp_automation_protocol_parsed_kind_t;

// A parsed line. id is the id replies use: the request's own, or "L<line number>" when it has
// none (or it could not be read). The strings (allocated with cJSON's allocator) and the JSON
// object are owned by the parsed line.
typedef struct fsapp_automation_protocol_parsed {
    fsapp_automation_protocol_parsed_kind_t kind;
    char *id;
    // For a request: its command and the whole object.
    char *command;
    cJSON *object;
    // For an error: what is wrong.
    char *error;
} fsapp_automation_protocol_parsed_t;

// Parses a line (too_long for one that was too long, fsapp_automation_protocol_take_line): a JSON
// object with a string cmd and an optional string id, without the fields reserved for scheduling
// (at, in, after_ms). Leading spaces and tabs are skipped before looking for a comment.
void fsapp_automation_protocol_parse_line(const char *line, int line_number, bool too_long,
                                          fsapp_automation_protocol_parsed_t *parsed);

// Frees what a parsed line owns.
void fsapp_automation_protocol_free_parsed(fsapp_automation_protocol_parsed_t *parsed);

// The types of a command's fields.
typedef enum fsapp_automation_protocol_type {
    FSAPP_AUTOMATION_PROTOCOL_STRING,
    // A JSON number with no fraction.
    FSAPP_AUTOMATION_PROTOCOL_INTEGER,
    FSAPP_AUTOMATION_PROTOCOL_NUMBER,
    FSAPP_AUTOMATION_PROTOCOL_BOOLEAN,
} fsapp_automation_protocol_type_t;

// A field a command takes, besides id and cmd.
typedef struct fsapp_automation_protocol_field {
    const char *name;
    fsapp_automation_protocol_type_t type;
    bool required;
} fsapp_automation_protocol_field_t;

// Checks a request's fields against the fields its command takes (count of them): returns NULL
// when they are right, else what is wrong (an unknown field, a field of the wrong type, a required
// field missing), to be freed with cJSON_free(). An integer is at most 2^53 either way.
char *fsapp_automation_protocol_check_fields(const cJSON *object,
                                             const fsapp_automation_protocol_field_t *fields,
                                             int count);

// ------------------------------------------------------------------------------------------------
// Replies.

// Makes a reply object: {"type": <type>, "id": <id>}, without id when it is NULL (an event). Its
// further fields are added with cJSON. Free it with cJSON_Delete().
cJSON *fsapp_automation_protocol_create_reply(const char *type, const char *id);

// The reply as one line of JSON, without a newline (free it with cJSON_free()), or NULL when out
// of memory.
char *fsapp_automation_protocol_format_reply(const cJSON *reply);

#ifdef __cplusplus
} // extern "C"
#endif

#endif /* FSAPP_AUTOMATION_PROTOCOL_H */
