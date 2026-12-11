# Playing a video or a song: decode a little ahead, keep the pictures in
# step with the sound.
#
#   p = Player("/disk/Videos/a.mp4")     MP4 / M4A / MOV (H.264 + AAC), or MP3
#   p.play(); p.pause(); p.seek(30.0)
#   p.update()        call it often (each frame of the desktop): True when a new picture is ready
#   p.draw(surface, rect)
#
# The clock follows the sound card (the time of the samples already heard)
# while the sound flows, and the timer otherwise: before the sound starts,
# when the card runs dry because decoding is slower than playing (a slow
# machine), and for a video without sound. So the position always moves on
# in real time. When the decoders cannot keep up, update() does not try to
# do everything that is due: each call has a time budget, late sound is
# skipped, and late pictures are dropped up to the next key frame (H.264
# P frames need the frames before them, so the decoder starts again there).
import time
from media import mp3 as _mp3
from media import aac as _aac
from media import h264 as _h264
import media
from media import mp4

AUDIO_AHEAD = 1.0          # seconds of sound decoded ahead of the speakers
LATE = 0.3                 # pictures this far behind the clock: drop up to a key frame if decoding is slow
AUDIO_BUDGET = 60          # ms of sound decoding per update() (at least one piece)
VIDEO_BUDGET = 80          # ms of picture decoding per update() (at least one picture)
SYNC = 0.12                # the sound this far from the timer: out of step (the card ran dry), start it again


class Player:
    def __init__(self, path):
        media.init()
        self.path = path
        self.movie = None
        self.video = self.audio = None          # mp4 tracks
        self.vdec = self.adec = None
        self.mp3 = None                         # (file, decoder) for an MP3
        self.duration = 0.0
        self.width = self.height = 0
        self.playing = False
        self.base = 0.0                         # media time where the clock started
        self.started = 0                        # ticks_ms when it started (timer clock)
        self.vi = self.ai = 0                   # next video / audio sample
        self.abase = 0.0                        # media time of the first sound fed to the card since it started
        self.lead = 0.1                         # seconds from feeding sound again to hearing it
        self.restarted = None                   # ticks_ms when the sound started again from the clock
        self.last = 0.0                         # the clock's last value (it never goes back while playing)
        self.need_key = False                   # pictures dropped: wait for a key frame
        self.frame_ms = 0                       # how long a picture takes to decode (running average)
        self.dropped = 0                        # pictures not decoded because they came too late
        self.shown = -1.0                       # time of the picture on screen
        self.ended = False
        self.error = None
        self.title = path.split("?")[0].rsplit("/", 1)[-1] or path
        low = path.lower().split("?")[0]
        if low.endswith(".mp3"):
            self._open_mp3(path)
        else:
            self._open_mp4(path)

    # ---- opening ----
    def _open_mp4(self, path):
        m = self.movie = mp4.open_file(path)
        self.duration = m.duration
        if m.video and m.video.codec in ("avc1", "avc3"):
            self.video = m.video
            self.vdec = _h264.H264()
            self.vdec.decode(m.video.headers)
            self.width, self.height = m.video.width, m.video.height
        elif m.video:
            self.error = "este vídeo usa el códec %s; SnakeyOS reproduce H.264" % m.video.codec
        if m.audio and m.audio.codec == "mp4a" and m.audio.config:
            self.audio = m.audio
            self.adec = _aac.AAC(m.audio.config)
        if not self.video and not self.audio:
            raise ValueError(self.error or "el archivo no tiene vídeo H.264 ni sonido AAC")

    def _open_mp3(self, path):
        if path.startswith(("http://", "https://")):
            from media.net import HttpFile
            f = HttpFile(path)
            size = f.size
        else:
            import os
            f = open(path, "rb")
            size = os.stat(path)[6]
        self.mp3 = {"file": f, "dec": _mp3.MP3(), "buf": b"", "size": size, "pos": 0, "rate": 44100,
                    "frame_bytes": 0}
        head = f.read(16384)
        f.seek(0)
        dec = _mp3.MP3()
        pcm, used = dec.decode(head)
        rate, chans = dec.format()
        dec.close()
        frame_samples = len(pcm) // (2 * chans) if pcm else 1152
        self.mp3["rate"] = rate
        if used:
            self.duration = size / float(used) * frame_samples / rate

    # ---- the clock ----
    def _sound(self):
        try:
            from kernel import sound
            return sound if sound.card else None
        except ImportError:
            return None

    def clock(self):
        """Seconds into the media playing now. It never goes back while playing."""
        if not self.playing:
            return self.base
        t = self.base + time.ticks_diff(time.ticks_ms(), self.started) / 1000.0
        s = self._sound()
        if s is not None and (self.audio or self.mp3) and s.busy():
            if self.restarted is not None:              # the card started: how long that took
                took = time.ticks_diff(time.ticks_ms(), self.restarted) / 1000.0
                self.lead = min(0.3, (self.lead + took) / 2)
                self.restarted = None
            a = self.abase + s.stream_position()
            if t - SYNC < a < t + SYNC:
                # the sound flows, so it leads: the timer is pulled towards it (smoothly, as the
                # card only says which buffer it plays) and goes on alone if the card runs dry
                t += (a - t) * 0.25
                self.base, self.started = t, time.ticks_ms()
        if t < self.last:
            t = self.last
        self.last = t
        return t

    # ---- controls ----
    def play(self):
        if self.ended:
            self.seek(0.0)
        if not self.playing:
            self._restart_audio(self.base)     # the sound queued before a pause was thrown away
        self.playing = True
        self.started = time.ticks_ms()
        self.last = self.base

    def pause(self):
        if self.playing:
            self.base = self.clock()
            self.playing = False
            s = self._sound()
            if s:
                s.stop()

    def toggle(self):
        self.pause() if self.playing else self.play()

    def seek(self, t):
        t = max(0.0, min(t, max(0.0, self.duration - 0.05)))
        was = self.playing
        self.base, self.ended = t, False
        if self.video:
            target = self.video.index_at(t)
            key = self.video.key_before(target)
            for i in range(key, target):               # decode from the key frame, quietly
                self.vdec.decode(self.video.read(i))
            self.vi = target
            self.need_key = False
        self._restart_audio(t)
        self.started = time.ticks_ms()
        self.last = t
        self.playing = was

    def _restart_audio(self, t):
        """Throw away the queued sound: the next sound fed is the one playing at t."""
        s = self._sound()
        if s:
            s.stop()
        self.abase = t
        if self.audio:
            self.ai = self.audio.index_at(t)
            if self.ai < self.audio.count():
                self.abase = self.audio.times[self.ai]
        if self.mp3:
            m = self.mp3
            pos = int(t / max(0.001, self.duration) * m["size"])
            m["file"].seek(pos)
            m["pos"], m["buf"] = pos, b""

    def _audio_next(self):
        """The media time of the next sound to decode."""
        if self.audio:
            return self.audio.times[self.ai] if self.ai < self.audio.count() else self.duration
        m = self.mp3
        return m["pos"] / float(max(1, m["size"])) * self.duration

    def close(self):
        s = self._sound()
        if s and self.playing:
            s.stop()
        self.playing = False
        for d in (self.vdec, self.adec):
            if d:
                d.close()
        if self.mp3:
            self.mp3["dec"].close()
            self.mp3["file"].close()
        if self.movie:
            self.movie.close()

    # ---- the work ----
    def _feed_audio(self, s, now):
        """Decode sound ahead of the card, for about AUDIO_BUDGET ms. False when there is no more."""
        if not (self.audio or self.mp3):
            return False
        heard = self.abase + s.stream_position() if s.busy() else self._audio_next()
        if heard < now - SYNC:
            # the sound fell behind the clock (decoding is slower than playing, or the machine
            # was busy): go on from the clock, or it would lag further and further behind the pictures
            self._restart_audio(now + self.lead)
            self.restarted = time.ticks_ms()
        t0 = time.ticks_ms()
        while s.queued_seconds() < AUDIO_AHEAD:
            if self.audio:
                if self.ai >= self.audio.count():
                    return False
                pcm = self.adec.decode(self.audio.read(self.ai))
                self.ai += 1
                if pcm:
                    rate, chans = self.adec.format()
                    s.feed(pcm, rate, chans, 16)
            else:
                m = self.mp3
                if len(m["buf"]) < 4096:
                    more = m["file"].read(16384)
                    m["buf"] += more
                    if not more and not m["buf"]:
                        return False
                pcm, used = m["dec"].decode(m["buf"])
                if not used:
                    m["buf"] = b""                      # nothing decodable left
                    return False
                m["buf"] = m["buf"][used:]
                m["pos"] += used
                if pcm:
                    rate, chans = m["dec"].format()
                    s.feed(pcm, rate, chans, 16)
            if time.ticks_diff(time.ticks_ms(), t0) >= AUDIO_BUDGET:
                break                                   # the rest next time
        return True

    def _decode_video(self, now):
        """Decode the pictures that are due (for about VIDEO_BUDGET ms). True when the picture changed."""
        v = self.video
        n = v.count()
        if self.vi >= n or v.times[self.vi] > now:
            return False
        due = v.index_at(now)                           # the picture that should be on screen
        if self.need_key or (now - v.times[self.vi] > LATE and
                             (due - self.vi + 1) * self.frame_ms > 1000 * LATE):
            # too late to catch up by decoding them all: go on from the latest key frame that is
            # due, or drop the pictures up to the next one (the picture on screen stays meanwhile)
            key = v.key_before(due)
            if key >= self.vi:
                self.dropped += key - self.vi
                self.vi = key
                self.need_key = False
            else:
                self.dropped += due + 1 - self.vi
                self.vi = due + 1
                self.need_key = True
                return False
        new = False
        t0 = time.ticks_ms()
        while self.vi < n and v.times[self.vi] <= now:
            t1 = time.ticks_ms()
            got = self.vdec.decode(v.read(self.vi))
            ms = time.ticks_diff(time.ticks_ms(), t1)
            self.frame_ms = ms if not self.frame_ms else (3 * self.frame_ms + ms + 3) // 4
            if got:
                new = True
                self.shown = v.times[self.vi]
            self.vi += 1
            if time.ticks_diff(time.ticks_ms(), t0) >= VIDEO_BUDGET:
                break                                   # the rest next time: the desktop must go on
        return new

    def update(self):
        """Decode what is due. True when there is a new picture to show."""
        if not self.playing:
            return False
        s = self._sound()
        more_sound = self._feed_audio(s, self.clock()) if s is not None else False
        if s is not None and not more_sound and (self.audio or self.mp3):
            s.stream_end()                              # the last bit of sound must play too
        new = self._decode_video(self.clock()) if self.video else False
        now = self.clock()
        done_video = not self.video or self.vi >= self.video.count()
        if now >= self.duration or (done_video and not more_sound and not (s and s.busy())):
            if now >= self.duration - 0.05 or not (self.audio or self.mp3):
                self.ended = True
                self.base = self.duration
                self.playing = False
        return new

    def draw(self, surface, rect):
        """The current picture, as big as fits in rect (keeping its shape). False if none."""
        if not self.vdec:
            return False
        x0, y0, w0, h0 = rect
        cx, cy, cw, ch = self.vdec.crop()
        if not cw or not ch:
            return False
        scale = min(w0 / float(cw), h0 / float(ch))
        w, h = max(1, int(cw * scale)), max(1, int(ch * scale))
        x, y = x0 + (w0 - w) // 2, y0 + (h0 - h) // 2
        sw, sh = surface.get_size()
        return self.vdec.draw(surface._buf, sw, sh, x, y, min(w, sw - x), min(h, sh - y))
