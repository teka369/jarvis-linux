"""Original articulated companion. Geometry, materials and lighting are generated locally."""

from __future__ import annotations

import math

import numpy as np

from ...core.events import AvatarState as State

VERTEX = """
#version 330
in vec3 pos;
in vec3 norm;
uniform mat4 world;
out vec3 N, P;
void main() {
    P = (world * vec4(pos,1.)).xyz;
    N = transpose(inverse(mat3(world))) * norm;
    gl_Position = vec4(P.x/2.8,-P.y/2.8,-P.z*.13,1.-P.z*.085);
}
"""
FRAGMENT = """
#version 330
in vec3 P,N;
out vec4 frag;
uniform vec3 base, accent;
uniform float shine, glow;
void main(){
    vec3 n = normalize(N);
    vec3 v = normalize(vec3(0.,0.,11.8)-P);
    vec3 r = reflect(-v,n);
    float fres = pow(1.-max(dot(n,v),0.),3.);
    float key = max(dot(n,normalize(vec3(-.5,.86,.6))),0.);
    float fill = max(dot(n,normalize(vec3(.9,.32,.25))),0.);
    float rim = max(dot(n,normalize(vec3(.55,.35,-.6))),0.);
    float floorLight = max(0.,-n.y);
    vec3 color = base*(vec3(.29,.35,.46)+.71*key+.24*fill);
    color += vec3(.93,.97,1.) * pow(max(0.,dot(r,normalize(vec3(-.52,.84,.46)))),18.) * shine;
    color += vec3(.28,.4,.63) * pow(max(0.,dot(r,normalize(vec3(.94,.42,.15)))),20.) * shine;
    color += (accent*.46+vec3(.11,.13,.18)) * (fres*.95+rim*.52+floorLight*.18);
    color += pow(max(0.,dot(r,normalize(vec3(.45,.8,-.55)))),12.)*vec3(.58,.84,1.);
    if (shine>0.88) {
        // Curved dark glass with narrow studio reflections.
        float band = smoothstep(.67,.73,r.y-.12*r.x) * (1.-smoothstep(.84,.89,r.y-.12*r.x));
        color = base + vec3(.09,.15,.24)*max(n.y,0.) + color*.30
               + band*vec3(.08,.13,.17) + fres*vec3(.12,.25,.32);
    }
    color = mix(color,base*1.05+vec3(.15),glow);
    frag = vec4(color,1.);
}
"""


def transform(x=0.0, y=0.0, z=0.0, rx=0.0, ry=0.0, rz=0.0):
    a, b, c = map(math.cos, (rx, ry, rz))
    u, v, w = map(math.sin, (rx, ry, rz))
    return np.array(
        [
            [c * b, c * v * u - w * a, c * v * a + w * u, x],
            [w * b, w * v * u + c * a, w * v * a - c * u, y],
            [-v, b * u, b * a, z],
            [0, 0, 0, 1],
        ],
        dtype="f4",
    )


def _mesh(shape):
    # Superellipsoids have smooth, box-like profiles. Compute exact normals
    # from the dual exponent to avoid facets along the helmet seams.
    lat, lon = np.mgrid[-np.pi / 2 : np.pi / 2 : 17j, 0 : 2 * np.pi : 33j]

    def sp(v, p):
        return np.sign(v) * np.abs(v) ** p

    def surface(p):
        c = sp(np.cos(lat), p)
        return [c * sp(np.cos(lon), p), sp(np.sin(lat), p), c * sp(np.sin(lon), p)]

    if shape == "ring":
        a = lat * 2
        normals = [np.cos(a) * np.cos(lon), np.cos(a) * np.sin(lon), np.sin(a)]
        tube = 1.0 + 0.055 * np.cos(a)
        coords = [tube * np.cos(lon), tube * np.sin(lon), 0.055 * np.sin(a)]
    else:
        coords = surface(shape)
        normals = surface(2 - shape)
    grid = np.stack(coords + normals, axis=-1).astype("f4")
    i = np.arange(lat.size, dtype="i4").reshape(lat.shape)[:-1, :-1]
    j = i + lat.shape[1]
    return grid.tobytes(), np.stack([i, i + 1, j, j, i + 1, j + 1], axis=-1).tobytes()


class Companion:
    """Render to RGBA with a depth buffer and MSAA, independent of Qt's window backend."""

    def __init__(self, size=384):
        import moderngl as gl

        self.ctx = gl.create_standalone_context(backend="egl", require=330)
        self.size = size
        self.software = any(
            k in self.ctx.info["GL_RENDERER"].lower() for k in ("llvmpipe", "softpipe", "swrast")
        )
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.buffer = self.ctx.simple_framebuffer(
            (size, size), components=4, samples=min(4, self.ctx.max_samples)
        )
        self.flat = self.ctx.simple_framebuffer((size, size), components=4)
        self.parts = {}
        for shape in (1.0, 0.70, 0.46, 0.24, "ring"):
            vertex, index = _mesh(shape)
            self.parts[shape] = self.ctx.vertex_array(
                self.program, [(self.ctx.buffer(vertex), "3f 3f", "pos", "norm")], self.ctx.buffer(index)
            )
        self.ctx.enable(gl.DEPTH_TEST)

    def _part(self, parent, pos, scale, color, shape=1.0, gloss=0.45, glow=0.0, rot=(0.0, 0.0, 0.0)):
        matrix = parent @ transform(*pos, *rot)
        matrix[:3, :3] *= scale
        self.program["world"].write(matrix.T.tobytes())
        self.program["base"].value = color
        self.program["glow"].value = glow
        self.program["shine"].value = gloss
        self.parts[shape].render()

    def frame(self, t, state, energy, accent, side="right", motion=True):
        with self.ctx:
            return self._render(t, state, energy, accent, side, motion)

    def _render(self, t, state, energy, accent, side, motion):
        self.buffer.use()
        self.buffer.clear(0, 0, 0, 0, depth=1)
        self.program["accent"].value = accent
        part = self._part
        ceramic = (0.89, 0.93, 1.0)
        trim = (0.22, 0.29, 0.41)
        steel = (0.12, 0.18, 0.28)
        carbon = (0.035, 0.061, 0.104)
        glass = (0.003, 0.013, 0.032)
        led = tuple(min(1.0, 0.15 + v * 1.1) for v in accent)
        direction = -1 if side == "right" else 1
        talking = state == State.SPEAKING
        listening = state == State.LISTENING
        working = state in (State.THINKING, State.SEARCHING, State.EXECUTING)
        if not motion:
            t, energy = 0, 0
        sway = math.sin(t * 1.75)
        root = transform(y=0.06 * sway, ry=direction * 0.13, rz=0.022 * math.sin(t * 1.32))
        pitch = (-0.085 if working else 0.05 if listening else 0.005) + (
            0.055 * energy if talking else 0.02 * sway
        )
        yaw = direction * (0.09 + 0.11 * math.sin(t * 0.91) + (0.14 if working else 0))
        tilt = direction * (0.12 if listening else 0.02) + 0.025 * math.cos(t * 1.5)
        head = root @ transform(0, 0.83, 0, pitch, yaw, tilt)

        # Porcelain shell, titanium gasket, inset visor and a tiny crown light.
        part(head, (0, 0, -0.10), (1.43, 1.095, 1.0), ceramic, 0.70)
        part(head, (0, -0.025, 0.36), (1.393, 0.995, 0.695), trim, 0.70)
        part(head, (0, -0.036, 0.415), (1.378, 0.978, 0.684), carbon, 0.70)
        part(head, (0, -0.043, 0.47), (1.33, 0.926, 0.67), glass, 0.70, 1.0)
        part(head, (0, 1.002, 0.45), (0.23, 0.023, 0.047), steel, 0.46)
        part(head, (0, 1.016, 0.466), (0.129, 0.016, 0.036), led, 0.46, glow=1.0)
        blink = max(0.085, min(1.0, abs((t + 1.3) % 4.8 - 2.4) * 11))
        for sign in (-1, 1):
            ear = head @ transform(sign * 1.398, -0.035, -0.02, ry=sign * math.pi / 2)
            part(ear, (0, 0, 0), (0.51, 0.579, 0.157), carbon, 0.70)
            part(ear, (0, 0, 0.113), (0.47, 0.55, 0.079), accent, 0.70, glow=0.85)
            part(ear, (0, 0, 0.18), (0.46, 0.536, 0.14), ceramic, 0.70)
            part(ear, (0, 0, 0.302), (0.25, 0.28, 0.055), trim, 0.70)
            part(ear, (0, 0, 0.351), (0.142, 0.16, 0.023), carbon, 0.70)
            part(ear, (0, 0, 0.374), (0.09, 0.10, 0.02), led, 0.70, glow=1.0)
            eye = head @ transform(sign * 0.503, 0.046, 1.122, ry=0.12 * sign, rz=sign * 0.045)
            height = (0.286 if listening else 0.247) * blink
            part(eye, (0, 0, 0), (0.124, height, 0.039), accent, 0.70, glow=0.92)
            part(eye, (0, 0.008, 0.028), (0.085, height * 0.858, 0.023), led, 0.70, glow=1.0)
            part(
                eye,
                (-0.026, 0.07 * blink, 0.048),
                (0.035, 0.085 * blink, 0.01),
                (0.75, 1.0, 1.0),
                0.70,
                glow=1.0,
            )
            for j in range(3):
                part(
                    head,
                    (sign * (0.74 + 0.056 * j), -0.323, 1.067 - 0.012 * j),
                    (0.012, 0.039, 0.025),
                    accent,
                    0.46,
                    glow=0.7,
                    rot=(0.0, 0.0, -0.35),
                )
        if talking or listening:
            for n in range(-4, 5):
                height = 0.018 + (0.035 + 0.14 * energy) * abs(math.cos(n * 1.2 + t * 8)) * (1 - abs(n) / 6)
                part(head, (n * 0.061, -0.40, 1.12), (0.015, height, 0.014), led, 0.70, glow=1.0)
        else:
            for n in range(-6, 7):
                x = n * 0.033
                part(head, (x, -0.434 + 0.043 * (n / 6) ** 2, 1.112), (0.025, 0.019, 0.014), led, glow=1.0)

        # Floating upper body and separated, independently animated shoulder pods.
        part(root, (0, -0.32, 0), (0.525, 0.29, 0.46), carbon, 0.46)
        part(root, (0, -0.41, 0), (0.535, 0.066, 0.474), accent, 0.46, glow=0.8)
        part(root, (0, -1.22, 0), (0.79, 0.68, 0.604), steel, 0.70)
        part(root, (0, -1.67, 0), (0.609, 0.20, 0.485), carbon, 0.46)
        part(root, (0, -1.822, 0), (0.46, 0.093, 0.395), led, 0.46, glow=1.0)
        part(root, (0, -1.914, 0), (0.391, 0.087, 0.365), trim, 0.46)
        part(root, (0, -0.98, 0.012), (0.945, 0.725, 0.668), ceramic, 0.70)
        part(root, (0, -0.977, 0.608), (0.465, 0.466, 0.12), trim, 0.70)
        part(root, (0, -0.977, 0.668), (0.423, 0.426, 0.125), carbon, 0.70)
        part(root, (0, -0.977, 0.768), (0.31, 0.31, 0.28), accent, "ring", glow=0.87)
        part(root, (0, -0.977, 0.777), (0.232, 0.232, 0.076), steel)
        part(root, (0, -0.977, 0.847), (0.144, 0.144, 0.057), led, glow=1.0)
        for sign in (-1, 1):
            lift = (0.28 if listening and sign == direction else 0.04) + 0.052 * math.sin(t * 2.1 + sign)
            arm = root @ transform(sign * 1.16, -1.057 + lift, -0.02, 0.15, 0, sign * (0.30 + lift))
            part(arm, (0, 0.124, -0.01), (0.324, 0.445, 0.373), carbon)
            part(arm, (0, 0.18, 0.02), (0.36, 0.42, 0.395), ceramic, 0.70)
            part(arm, (0, -0.094, 0.0), (0.332, 0.075, 0.355), accent, 0.46, glow=0.76)
            part(arm, (0, -0.356, 0.03), (0.312, 0.38, 0.365), ceramic, 0.70)
            part(arm, (0, -0.621, 0.048), (0.236, 0.187, 0.291), trim, 0.70)
            part(arm, (0, -0.744, 0.054), (0.151, 0.068, 0.218), led, 0.70, glow=0.86)
            part(arm, (0, 0.24, 0.407), (0.12, 0.035, 0.019), trim, 0.46)
        self.ctx.copy_framebuffer(self.flat, self.buffer)
        return self.flat.read(components=4, alignment=1)
