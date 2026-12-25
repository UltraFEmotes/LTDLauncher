/* LTD: Windows, put in front of every host source (build.py): printf writes its line to the log at once, as one write.
 * An unbuffered stdout that goes to a file or a pipe is written letter by letter there: 14 seconds of the drawing thread in the
 * first minutes of a start (26 Dec 2026). Linux and macOS write whole lines by themselves. */
#if defined(_WIN32) && !defined(LTD_LOG_H)
#define LTD_LOG_H
#include <stdio.h>
#ifdef __cplusplus
extern "C"
#endif
int ltd_printf(const char *fmt, ...);
#define printf ltd_printf
#endif
