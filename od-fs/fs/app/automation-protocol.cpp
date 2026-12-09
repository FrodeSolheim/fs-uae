/*
 * The automation channel's protocol: lines, requests and replies (see
 * fs/app/automation-protocol.h).
 *
 * Copyright (c) 2026 Frode Solheim
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "fs/app/automation-protocol.h"

#include <cstring>

#include <string>

// -------------------------------------------------------------------------------------------------
// Lines.

struct fsapp_automation_protocol_lines {
    size_t max_bytes;
    // The input not yet split, from the start of the line being read.
    std::string pending;
    // Whether the line being read is already too long (its bytes are skipped until its newline).
    bool skipping;
    bool ended;
    // The line last taken, and the number of lines taken.
    std::string line;
    int line_number;
};

fsapp_automation_protocol_lines_t *fsapp_automation_protocol_create_lines(size_t max_bytes)
{
    fsapp_automation_protocol_lines_t *lines = new fsapp_automation_protocol_lines_t();
    lines->max_bytes = max_bytes;
    lines->skipping = false;
    lines->ended = false;
    lines->line_number = 0;
    return lines;
}

void fsapp_automation_protocol_destroy_lines(fsapp_automation_protocol_lines_t *lines)
{
    delete lines;
}

void fsapp_automation_protocol_add_input(fsapp_automation_protocol_lines_t *lines, const char *data,
                                         size_t size)
{
    lines->pending.append(data, size);
}

void fsapp_automation_protocol_end_input(fsapp_automation_protocol_lines_t *lines)
{
    lines->ended = true;
}

bool fsapp_automation_protocol_take_line(fsapp_automation_protocol_lines_t *lines,
                                         const char **line, int *line_number, bool *too_long)
{
    while (true) {
        size_t end = lines->pending.find('\n');
        if (end == std::string::npos) {
            if (lines->ended && (!lines->pending.empty() || lines->skipping)) {
                // The last line, without a newline.
                end = lines->pending.size();
            } else {
                // Not a whole line yet: a line that is already too long is skipped as it comes,
                // so that it is not kept whole. One more byte may be its carriage return.
                if (lines->pending.size() > lines->max_bytes + 1) {
                    lines->skipping = true;
                    lines->pending.clear();
                }
                return false;
            }
        }
        size_t length = end;
        if (length > 0 && lines->pending[length - 1] == '\r') {
            length--;
        }
        bool skipped = lines->skipping || length > lines->max_bytes;
        lines->line.assign(skipped ? "" : lines->pending.substr(0, length));
        lines->pending.erase(0, end < lines->pending.size() ? end + 1 : end);
        lines->skipping = false;
        lines->line_number++;
        *line = lines->line.c_str();
        *line_number = lines->line_number;
        *too_long = skipped;
        return true;
    }
}

// -------------------------------------------------------------------------------------------------
// Requests.

// The fields reserved for scheduling, which v1 does not have.
static const char *const g_reserved_fields[] = {"at", "in", "after_ms"};

// A copy of the string made with cJSON's allocator (freed with cJSON_free).
static char *copy_string(const std::string &text)
{
    char *copy = (char *)cJSON_malloc(text.size() + 1);
    if (copy != NULL) {
        memcpy(copy, text.c_str(), text.size() + 1);
    }
    return copy;
}

static void set_error(fsapp_automation_protocol_parsed_t *parsed, const std::string &error)
{
    parsed->kind = FSAPP_AUTOMATION_PROTOCOL_ERROR;
    parsed->error = copy_string(error);
    cJSON_Delete(parsed->object);
    parsed->object = NULL;
    cJSON_free(parsed->command);
    parsed->command = NULL;
}

void fsapp_automation_protocol_parse_line(const char *line, int line_number, bool too_long,
                                          fsapp_automation_protocol_parsed_t *parsed)
{
    memset(parsed, 0, sizeof(*parsed));
    std::string line_id = "L" + std::to_string(line_number);
    parsed->id = copy_string(line_id);
    if (too_long) {
        set_error(parsed, "request longer than " +
                              std::to_string(FSAPP_AUTOMATION_PROTOCOL_MAX_LINE_BYTES) + " bytes");
        return;
    }
    const char *start = line + strspn(line, " \t");
    if (start[0] == '\0' || start[0] == '#') {
        parsed->kind = FSAPP_AUTOMATION_PROTOCOL_IGNORED;
        return;
    }
    const char *end = NULL;
    parsed->object = cJSON_ParseWithOpts(start, &end, true);
    if (parsed->object == NULL) {
        set_error(parsed, "invalid JSON");
        return;
    }
    if (!cJSON_IsObject(parsed->object)) {
        set_error(parsed, "not a JSON object");
        return;
    }
    const cJSON *id = cJSON_GetObjectItemCaseSensitive(parsed->object, "id");
    if (id != NULL) {
        if (!cJSON_IsString(id)) {
            set_error(parsed, "id must be a string");
            return;
        }
        cJSON_free(parsed->id);
        parsed->id = copy_string(id->valuestring);
    }
    const cJSON *command = cJSON_GetObjectItemCaseSensitive(parsed->object, "cmd");
    if (command == NULL) {
        set_error(parsed, "missing field: cmd");
        return;
    }
    if (!cJSON_IsString(command)) {
        set_error(parsed, "cmd must be a string");
        return;
    }
    for (const char *reserved : g_reserved_fields) {
        if (cJSON_GetObjectItemCaseSensitive(parsed->object, reserved) != NULL) {
            set_error(parsed, std::string("reserved field: ") + reserved +
                                  " (scheduling is not supported)");
            return;
        }
    }
    parsed->kind = FSAPP_AUTOMATION_PROTOCOL_REQUEST;
    parsed->command = copy_string(command->valuestring);
}

void fsapp_automation_protocol_free_parsed(fsapp_automation_protocol_parsed_t *parsed)
{
    cJSON_free(parsed->id);
    cJSON_free(parsed->command);
    cJSON_free(parsed->error);
    cJSON_Delete(parsed->object);
    memset(parsed, 0, sizeof(*parsed));
}

static bool is_integer(const cJSON *value)
{
    if (!cJSON_IsNumber(value)) {
        return false;
    }
    double number = value->valuedouble;
    // Within the range where a double holds every integer (2^53).
    return number == (double)(int64_t)number && number >= -9007199254740992.0 &&
           number <= 9007199254740992.0;
}

// What a value of the type must be, for the error, or NULL when the value is of the type.
static const char *check_type(const cJSON *value, fsapp_automation_protocol_type_t type)
{
    switch (type) {
    case FSAPP_AUTOMATION_PROTOCOL_STRING:
        return cJSON_IsString(value) ? NULL : "a string";
    case FSAPP_AUTOMATION_PROTOCOL_INTEGER:
        return is_integer(value) ? NULL : "an integer";
    case FSAPP_AUTOMATION_PROTOCOL_NUMBER:
        return cJSON_IsNumber(value) ? NULL : "a number";
    case FSAPP_AUTOMATION_PROTOCOL_BOOLEAN:
        return cJSON_IsBool(value) ? NULL : "true or false";
    }
    return "unknown";
}

char *fsapp_automation_protocol_check_fields(const cJSON *object,
                                             const fsapp_automation_protocol_field_t *fields,
                                             int count)
{
    for (const cJSON *item = object->child; item != NULL; item = item->next) {
        if (strcmp(item->string, "id") == 0 || strcmp(item->string, "cmd") == 0) {
            continue;
        }
        const fsapp_automation_protocol_field_t *field = NULL;
        for (int i = 0; i < count; i++) {
            if (strcmp(fields[i].name, item->string) == 0) {
                field = &fields[i];
                break;
            }
        }
        if (field == NULL) {
            return copy_string(std::string("unknown field: ") + item->string);
        }
        const char *expected = check_type(item, field->type);
        if (expected != NULL) {
            return copy_string(std::string(field->name) + " must be " + expected);
        }
    }
    for (int i = 0; i < count; i++) {
        if (fields[i].required &&
            cJSON_GetObjectItemCaseSensitive(object, fields[i].name) == NULL) {
            return copy_string(std::string("missing field: ") + fields[i].name);
        }
    }
    return NULL;
}

// -------------------------------------------------------------------------------------------------
// Replies.

cJSON *fsapp_automation_protocol_create_reply(const char *type, const char *id)
{
    cJSON *reply = cJSON_CreateObject();
    if (reply == NULL) {
        return NULL;
    }
    cJSON_AddStringToObject(reply, "type", type);
    if (id != NULL) {
        cJSON_AddStringToObject(reply, "id", id);
    }
    return reply;
}

char *fsapp_automation_protocol_format_reply(const cJSON *reply)
{
    return cJSON_PrintUnformatted(reply);
}
