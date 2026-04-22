from flask import Flask, render_template, request, redirect, url_for, flash, session
from neo4j import GraphDatabase
import datetime

app = Flask(__name__)
app.secret_key = "redcorp_key_2026"

# --- CONFIGURACIÓN DE NEO4J ---
uri = "neo4j://localhost:7687"
driver = GraphDatabase.driver(uri, auth=("neo4j", "12345678"))

def get_db():
    return driver.session()

# --- AUTENTICACIÓN ---

@app.route('/auth', methods=['POST'])
def auth():
    username = request.form.get('username', '').strip()
    if not username:
        flash("Por favor, ingresa un nombre de usuario.", "warning")
        return redirect(url_for('index'))

    query = """
    MERGE (u:User {username: $username})
    ON CREATE SET u.created_at = $time
    RETURN u.username AS user
    """
    fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with get_db() as db_session:
            result = db_session.run(query, username=username, time=fecha).single()
            if result:
                session['username'] = result['user']
                flash(f"¡Hola @{username}! Bienvenid@ a RedCorp.", "success")
            else:
                flash("No se pudo crear o encontrar el usuario.", "danger")
    except Exception as e:
        flash(f"Error de conexión con la base de datos: {str(e)}", "danger")
    return redirect(url_for('index'))

@app.route('/')
def index():
    current_user = session.get('username')
    posts_list = []
    sug_list = []

    with get_db() as db_session:
        return_clause = """
        // Primero contamos likes de forma aislada
            OPTIONAL MATCH (p)<-[:LIKES]-(l)
            WITH p, u, count(DISTINCT l) AS total_likes
            
            // Luego buscamos los comentarios de forma aislada
            OPTIONAL MATCH (comment_user:User)-[:WROTE]->(c:Comment)-[:ON_POST]->(p)
            
            // Agrupamos usando DISTINCT para evitar duplicados por el producto cartesiano
            WITH p, u, total_likes, 
                count(DISTINCT c) AS total_comments,
                collect(DISTINCT {
                    author: comment_user.username, 
                    text: c.text, 
                    time: c.timestamp
                }) AS raw_comments_list

            // Limpiamos la lista para eliminar entradas nulas si no hay comentarios
            WITH p, u, total_likes, total_comments,
                [comm in raw_comments_list WHERE comm.author IS NOT NULL] AS final_comments
            
            RETURN u.username AS author, 
                p.content AS content, 
                p.timestamp AS date, 
                id(p) AS post_id, 
                total_likes AS likes,
                total_comments AS comment_count,
                final_comments AS comments_list
            ORDER BY p.timestamp DESC LIMIT 10
        """

        if current_user:
            query_following = f"""
                MATCH (me:User {{username: $username}})-[:FOLLOWS]->(u:User)-[:CREATED]->(p:Post)
                {return_clause}
            """
            results = db_session.run(query_following, username=current_user)
            posts_list = [record for record in results]

            if not posts_list:
                query_global = f"""
                    MATCH (u:User)-[:CREATED]->(p:Post)
                    WHERE u.username <> $username
                    {return_clause}
                """
                results_global = db_session.run(query_global, username=current_user)
                posts_list = [record for record in results_global]

            sug_query = """
                MATCH (u:User {username: $username})-[:FOLLOWS]->(f)-[:FOLLOWS]->(fof)
                WHERE NOT (u)-[:FOLLOWS]->(fof) AND u <> fof
                RETURN DISTINCT fof.username AS username LIMIT 5
            """
            sug_list = [rec['username'] for rec in db_session.run(sug_query, username=current_user)]
            if not sug_list:
                random_sug = "MATCH (other:User) WHERE other.username <> $username AND NOT (:User {username:$username})-[:FOLLOWS]->(other) RETURN other.username AS username LIMIT 5"
                sug_list = [rec['username'] for rec in db_session.run(random_sug, username=current_user)]
        else:
            public_query = f"""
                MATCH (u:User)-[:CREATED]->(p:Post)
                {return_clause}
            """
            posts_list = [record for record in db_session.run(public_query)]

    return render_template('index.html', posts=posts_list, suggestions=sug_list, user=current_user)

@app.route('/logout')
def logout():
    session.clear()
    flash("Has cerrado sesión correctamente.", "info")
    return redirect(url_for('index'))

@app.route('/post', methods=['POST'])
def create_post():
    if 'username' not in session:
        flash("Inicia sesión para publicar.", "danger")
        return redirect(url_for('index'))
    content = request.form.get('content')
    username = session['username']
    fecha_actual = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    query = """
    MATCH (u:User {username: $username})
    CREATE (p:Post {content: $content, timestamp: $time})
    CREATE (u)-[:CREATED]->(p)
    """
    try:
        with get_db() as db_session:
            db_session.run(query, username=username, content=content, time=fecha_actual)
        flash("¡Publicado!", "success")
    except Exception as e:
        flash(f"Error al publicar: {str(e)}", "danger")
    return redirect(url_for('index'))

@app.route('/follow/<target_user>')
def follow_user(target_user):
    if 'username' not in session:
        flash("Inicia sesión para seguir personas.", "warning")
        return redirect(url_for('index'))
    current_user = session['username']
    query = """
    MATCH (me:User {username: $me}), (them:User {username: $them})
    MERGE (me)-[:FOLLOWS]->(them)
    """
    with get_db() as db_session:
        db_session.run(query, me=current_user, them=target_user)
    flash(f"Ahora sigues a @{target_user}", "info")
    return redirect(url_for('index'))

@app.route('/like/<post_id>')
def like_post(post_id):
    if 'username' not in session:
        flash("Debes iniciar sesión para dar Me gusta.", "warning")
        return redirect(url_for('index'))
    current_user = session['username']
    query = """
    MATCH (u:User {username: $username}), (p:Post)
    WHERE id(p) = toInteger($post_id)
    MERGE (u)-[:LIKES]->(p)
    """
    try:
        with get_db() as db_session:
            db_session.run(query, username=current_user, post_id=post_id)
    except Exception as e:
        flash(f"Error al procesar el Like: {e}", "danger")
    return redirect(url_for('index'))

@app.route('/comment', methods=['POST'])
def add_comment():
    if 'username' not in session:
        flash("Inicia sesión para comentar", "danger")
        return redirect(url_for('index'))
    username = session['username']
    post_id = request.form.get('post_id')
    text = request.form.get('comment_text')
    fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not post_id or not text:
        return redirect(url_for('index'))
    query = """
    MATCH (u:User {username: $username}), (p:Post)
    WHERE id(p) = toInteger($post_id)
    CREATE (c:Comment {text: $text, timestamp: $time})
    CREATE (u)-[:WROTE]->(c)-[:ON_POST]->(p)
    """
    try:
        with get_db() as db_session:
            db_session.run(query, username=username, post_id=post_id, text=text, time=fecha)
        flash("Comentario añadido", "success")
    except Exception as e:
        flash(f"Error al comentar: {e}", "danger")
    return redirect(url_for('index'))


# =============================================================================
# RUTA: /explore  —  Amigos de amigos + estadísticas generales
# =============================================================================

@app.route('/explore')
def explore():
    current_user = session.get('username')

    friends_of_friends = []   # Personas a 2 saltos
    network_stats     = {}    # Estadísticas generales del grafo

    with get_db() as db_session:

        # ── 1. AMIGOS DE AMIGOS ──────────────────────────────────────────────
        if current_user:
            fof_query = """
                MATCH (me:User {username: $username})-[:FOLLOWS]->(friend)-[:FOLLOWS]->(fof:User)
                WHERE NOT (me)-[:FOLLOWS]->(fof)
                  AND fof.username <> $username
                OPTIONAL MATCH (fof)<-[:FOLLOWS]-(followers)
                WITH fof,
                     count(DISTINCT friend)    AS mutual_friends,
                     count(DISTINCT followers) AS total_followers
                ORDER BY mutual_friends DESC, total_followers DESC
                LIMIT 12
                RETURN fof.username      AS username,
                       mutual_friends,
                       total_followers
            """
            results = db_session.run(fof_query, username=current_user)
            friends_of_friends = [dict(r) for r in results]

        # ── 2. ESTADÍSTICAS GENERALES DEL GRAFO ─────────────────────────────
        stats_query = """
            MATCH (u:User)
            WITH count(u) AS total_users
            MATCH ()-[f:FOLLOWS]->()
            WITH total_users, count(f) AS total_follows
            MATCH ()-[:CREATED]->(p:Post)
            WITH total_users, total_follows, count(p) AS total_posts
            MATCH ()-[:LIKES]->()
            WITH total_users, total_follows, total_posts, count(*) AS total_likes
            RETURN total_users, total_follows, total_posts, total_likes
        """
        stats_result = db_session.run(stats_query).single()
        if stats_result:
            network_stats = dict(stats_result)

    return render_template(
        'explore.html',
        user=current_user,
        friends_of_friends=friends_of_friends,
        network_stats=network_stats,
    )


if __name__ == '__main__':
    try:
        with driver.session() as db_session:
            db_session.run("RETURN 1")
        print("✅ RedCorp conectada a Neo4j")
    except Exception as e:
        print(f"❌ Error de conexión: {e}")
    app.run(debug=True, port=5000)