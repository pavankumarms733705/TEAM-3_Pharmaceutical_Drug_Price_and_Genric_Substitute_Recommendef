# DFS - CAMPUS NAVIGATION

campus = {
    "G": ["A", "C", "S"],
    "A": ["G", "L", "B1"],
    "C": ["G", "B1", "U"],
    "S": ["G", "U"],
    "L": ["A", "B2"],
    "B1": ["A", "C", "B2"],
    "U": ["C", "S", "CL"],
    "B2": ["L", "B1", "CL"],
    "CL": ["B2", "U"]
}

def build_path(parent, goal):
    path = []
    node = goal
    while node is not None:
        path.append(node)
        node = parent[node]
    return path[::-1]

def dfs(graph, u, goal, visited=None, parent=None):
    if visited is None:
        visited, parent = set(), {u: None}
    visited.add(u)
    if u == goal:
        return build_path(parent, goal)
    for v in graph[u]:
        if v not in visited:
            parent[v] = u
            result = dfs(graph, v, goal, visited, parent)
            if result:
                return result
    return None

def main():
    path = dfs(campus, "G", "CL")
    print("DFS Path:", path)
    print("Edges used:", len(path) - 1)
    print("Program Completed")

main()