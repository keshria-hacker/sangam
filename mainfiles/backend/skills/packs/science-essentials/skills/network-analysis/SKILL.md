---
id: network-analysis
name: Network Analysis
category: engineering
invocation: both
description: "Network and graph analysis — build the graph from explicit edge rules, measure centrality and community structure, and check that the result survives a null model. Use when analysing relationships, connections, or flows as a network."
tags: [networks, graphs, centrality]
triggers: ["network analysis", "graph centrality"]
---

# Network Analysis

## Process
1. **Define nodes and edges explicitly** — what counts as a node,
   what counts as a connection, directed or undirected, weighted or
   not. Two graphs built from different edge rules are two different
   claims.
2. **Describe the graph first** — size, density, degree distribution,
   disconnected components. A measure computed on a graph with
   isolated components means something different from the same
   number on a connected one.
3. **Measure with the measure named** — degree, betweenness,
   eigenvector, PageRank. Never report a node as "central" without
   saying central by which measure; the measures disagree on purpose.
4. **Find communities, then validate them** — modularity or
   label-propagation, checked against a null model (a random graph
   with the same degree sequence) or a robustness check (does the
   community survive removing 10% of the edges?).
5. **Check the confounder** — before believing a structural finding,
   ask what else explains it (node degree, node age, sampling
   bias). A hub that is a hub because it was sampled more is not a
   discovery.

## Rules
- The edge rule is part of the result: changing it changes the
  graph, so it is stated next to every finding, not buried.
- Report disconnected components and isolates; do not silently drop
  them from the analysis.
- A community that appears only at one resolution or one seed is
  reported as unstable, not as a finding.

## Validation checklist
- [ ] Node and edge definitions are stated (what counts as a connection, directed or not, weighted or not).
- [ ] Centrality is reported with the measure named (degree, betweenness, eigenvector — not just "central").
- [ ] Communities are validated against a null model or a robustness check.
- [ ] The graph's size, density, and disconnected components are reported.
- [ ] Findings are checked against a confounder (for example node degree explaining the effect).
