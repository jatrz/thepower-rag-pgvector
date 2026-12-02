"""Corrective RAG propio, orquestado con LangGraph.

No importa plantillas de otros proyectos. La recuperación sigue siendo la de
PostgreSQL con el rol de la empresa; LangGraph solo decide la ruta.
"""

from src.crag.grafo import diagrama_mermaid, ejecutar_crag

__all__ = ["diagrama_mermaid", "ejecutar_crag"]
