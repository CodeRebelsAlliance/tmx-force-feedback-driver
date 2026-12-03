/*
 * libtmxffshim - userspace workaround for hid-t150's constant-force direction bug.
 *
 * hid-t150 computes the constant-force level as
 *
 *     level * sin(direction)
 *
 * but Linux FF direction 0 is "right" and 0x8000 is "left"; for a wheel the
 * force along the steering axis is proportional to cos(direction), not
 * sin(direction).  As a result a game that uploads a constant effect with
 * direction 0 or 0x8000 gets zero force.
 *
 * This shim intercepts EVIOCSFF and rotates constant-effect directions by
 * -90 degrees, so hid-t150's sin() produces the correct signed force:
 *
 *     sin(direction - 90) == -cos(direction)
 *
 * Build:
 *   gcc -shared -fPIC -O2 -Wall -Wextra -o libtmxffshim.so ff_direction_shim.c -ldl
 *
 * Use:
 *   LD_PRELOAD=/path/libtmxffshim.so <game>
 *
 * Set TMX_FF_SHIM_LOG=/tmp/tmx-ff.log to record every FF effect the process
 * uploads.  The shim changes only FF_CONSTANT; all other effects pass through.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <linux/input.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int (*real_ioctl)(int, unsigned long, ...) = NULL;
static int log_fd = -2;

static void shim_log(const char *line)
{
    if (log_fd == -2) {
        const char *path = getenv("TMX_FF_SHIM_LOG");
        log_fd = path ? open(path, O_WRONLY | O_CREAT | O_APPEND, 0644) : -1;
    }
    if (log_fd >= 0)
        (void)write(log_fd, line, strlen(line));
}

static const char *effect_name(unsigned short type)
{
    switch (type) {
    case FF_RUMBLE: return "RUMBLE";
    case FF_PERIODIC: return "PERIODIC";
    case FF_CONSTANT: return "CONSTANT";
    case FF_SPRING: return "SPRING";
    case FF_FRICTION: return "FRICTION";
    case FF_DAMPER: return "DAMPER";
    case FF_INERTIA: return "INERTIA";
    case FF_RAMP: return "RAMP";
    default: return "OTHER";
    }
}

int ioctl(int fd, unsigned long request, ...)
{
    va_list ap;
    void *arg;

    va_start(ap, request);
    arg = va_arg(ap, void *);
    va_end(ap);

    if (!real_ioctl)
        real_ioctl = dlsym(RTLD_NEXT, "ioctl");

    if (request == EVIOCSFF && arg) {
        struct ff_effect *effect = (struct ff_effect *)arg;
        unsigned short old_dir = effect->direction;
        int level = 0;

        if (effect->type == FF_CONSTANT)
            level = effect->u.constant.level;

        char line[256];
        snprintf(line, sizeof(line),
                 "EVIOCSFF type=%s(%u) id=%d dir=0x%04x level=%d\n",
                 effect_name(effect->type), effect->type, effect->id,
                 old_dir, level);
        shim_log(line);

        if (effect->type == FF_CONSTANT) {
            /* Rotate -90 degrees to compensate hid-t150's sin() projection. */
            effect->direction = (unsigned short)((old_dir + 0xC000u) & 0xFFFFu);
            snprintf(line, sizeof(line),
                     "  adjusted dir=0x%04x -> 0x%04x\n",
                     old_dir, effect->direction);
            shim_log(line);
        }
    }

    return real_ioctl(fd, request, arg);
}
