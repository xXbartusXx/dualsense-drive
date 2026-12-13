"""Plan pad-centre paths inside the user's polygon in camera coordinates."""
import heapq
import math
import numpy as np
from shapely import covers, linestrings, prepare
from shapely.geometry import LineString, Point, Polygon, MultiPoint
from shapely.ops import nearest_points
from silhouette import transform


def radius_of(shell, r):
    # A full rotation about the tracking point must fit at every bend.
    return float(np.linalg.norm(shell, axis=1).max()) * r / 47


def swept(area, start, end, r, shell, heading, margin=0.):
    """Continuous translation, including the space between the two grips."""
    cloud = np.vstack([transform(p, r, heading, shell) for p in (start, end)])
    body = MultiPoint(cloud).convex_hull
    if margin:
        body = body.buffer(margin, quad_segs=4)
    return area.covers(body)


def leg_clear(area, start, end, r, shell, heading, final=True):
    line = LineString([start, end])
    radius = radius_of(shell, r)
    if not area.covers(line):
        return False
    if line.distance(area.boundary) >= radius:
        return True
    # The first/last few pixels may be too near a wall to turn in place.
    # Check the whole oriented body over the leg, not a smaller circle.
    if not final and Point(end).distance(area.boundary) < radius:
        return False
    if final and line.length < .5*r and swept(area, start, end, r, shell, heading, .5):
        return True
    bearing = math.degrees(math.atan2(end[1]-start[1], end[0]-start[0]))
    delta = (bearing-heading+180) % 360-180
    if abs(delta) > 165:
        bearing += 180
    return swept(area, start, end, r, shell, bearing, .75)


def shortest(core, start, goal):
    """A* on a visibility graph. Only reflex vertices can shorten a detour."""
    # Projected points can round to the outside of a slanted segment by
    # a few ulps. Use a subpixel tolerance only for visibility queries.
    visible = core.buffer(1e-7, join_style='mitre')
    prepare(visible)
    if visible.covers(LineString([start, goal])):
        return [goal]
    coords = np.array(core.exterior.coords[:-1])
    incoming = coords - np.roll(coords, 1, axis=0)
    outgoing = np.roll(incoming, -1, axis=0)
    cross = incoming[:, 0]*outgoing[:, 1] - incoming[:, 1]*outgoing[:, 0]
    reflex = coords[cross < 0 if core.exterior.is_ccw else cross > 0]
    nodes = np.vstack([start, goal, reflex])
    cost = np.full(len(nodes), np.inf)
    cost[0] = 0.
    parent = {}
    queue = [(0., 0., 0)]
    while queue:
        _, length, i = heapq.heappop(queue)
        if length > cost[i]:
            continue
        if i == 1:
            result = []
            while i:
                result.append(tuple(map(float, nodes[i])))
                i = parent[i]
            return result[::-1]
        proposed = length + np.linalg.norm(nodes-nodes[i], axis=1)
        indices = np.flatnonzero(proposed < cost-1e-7)
        if not len(indices):
            continue
        edges = linestrings(np.stack([np.broadcast_to(nodes[i], (len(indices), 2)),
                                      nodes[indices]], axis=1))
        for j in indices[covers(visible, edges)]:
            parent[j] = i
            cost[j] = proposed[j]
            heapq.heappush(queue, (cost[j]+math.dist(nodes[j], goal), cost[j], int(j)))
    return None


def plan(area, start, goal, r, shell, heading):
    """Return successive targets including the goal, or None if blocked."""
    start, goal = tuple(start), tuple(goal)
    if not area.covers(Point(start)) or not area.covers(Point(goal)):
        return None
    if math.dist(start, goal) < 1e-6:
        return [goal]
    disk = radius_of(shell, r)
    direct = LineString([start, goal])
    if area.covers(direct) and direct.distance(area.boundary) >= disk+1:
        return [goal]
    if math.dist(start, goal) < .5*r and swept(area, start, goal, r, shell, heading, .5):
        return [goal]
    # Prefer space for drift and steering. Never bridge disconnected components
    # of the inset, even if the unshrunk polygon has a narrow passage.
    for extra in (.15*r, .065*r, .8):
        inset = area.buffer(-(disk+extra), join_style='mitre')
        for core in getattr(inset, 'geoms', (inset,)):
            if core.is_empty or not isinstance(core, Polygon):
                continue
            ends = [nearest_points(core, Point(p))[0] for p in (start, goal)]
            if any(pt.distance(Point(p)) > .52*r for p, pt in zip((start, goal), ends)):
                continue
            a, b = [tuple(pt.coords[0]) for pt in ends]
            middle = shortest(core, a, b) if a != b else []
            if middle is None:
                continue
            targets = [a, *middle, goal]
            # Drop artificial projections only if the resulting swept leg fits.
            if len(targets)>2 and leg_clear(area, targets[-3], goal, r, shell,
                                            math.degrees(math.atan2(goal[1]-targets[-3][1], goal[0]-targets[-3][0]))):
                targets.pop(-2)
            if len(targets)>1 and leg_clear(area, start, targets[1], r, shell, heading, len(targets)==2):
                targets.pop(0)
            if math.dist(start, targets[0]) < 1e-6 and len(targets)>1:
                targets.pop(0)
            if len(targets)>1 and math.dist(goal, targets[-2]) < 1e-6:
                targets.pop(-2)
            if not leg_clear(area, start, targets[0], r, shell, heading, len(targets)==1):
                continue
            if len(targets)>1:
                tail = targets[-2]
                angle = math.degrees(math.atan2(goal[1]-tail[1], goal[0]-tail[0]))
                if not leg_clear(area, tail, goal, r, shell, angle):
                    continue
            if all(LineString([u, v]).distance(area.boundary) >= disk
                   for u, v in zip(targets[:-2], targets[1:-1])):
                return targets
    return None
