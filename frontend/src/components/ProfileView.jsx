import React, { useState, useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { api, getCachedProfile, setCachedProfile } from '../utils/api';
import { sound } from '../utils/sound';
import SphereGridSkillTree from './SphereGridSkillTree';
import GrowthTriadRadar from './GrowthTriadRadar';
import { formatIST, formatISTDate, formatISTTime, formatLastOnline } from '../utils/dateUtils';
import {
  loadImageFromFile,
  cropAndCompressAvatar,
  cropAndCompressBanner
} from '../utils/imageCompressor';
import {
  User, Trophy, Shield, Activity, Target, Zap, Clock, CheckCircle2,
  XCircle, ArrowLeft, ArrowRight, AlertTriangle, RefreshCw, Flame, Edit3, BookOpen, Award,
  Swords, TrendingUp, Sparkles, Calendar, GraduationCap, Pin, PinOff,
  ChevronRight, Lock, Check, Layers, BarChart2, Star, Send,
  Share2, Eye, FileText, Search, Upload, Image as ImageIcon, Trash2,
  ZoomIn, ZoomOut, Move
} from 'lucide-react';

const SUBDIVISION_STYLES = {
  // BRONZE SUB-TIERS
  'BRONZE III': {
    tier: 'Bronze',
    ringStyle: 'ring-4 ring-amber-800/80 shadow-[0_0_15px_rgba(180,83,9,0.5)]',
    divStyle: 'text-amber-500 bg-amber-950/90 border-amber-800/60',
    glowColor: 'rgba(180, 83, 9, 0.45)',
  },
  'BRONZE II': {
    tier: 'Bronze',
    ringStyle: 'ring-4 ring-amber-600/90 shadow-[0_0_18px_rgba(217,119,6,0.6)]',
    divStyle: 'text-amber-400 bg-amber-900/90 border-amber-600/70',
    glowColor: 'rgba(217, 119, 6, 0.55)',
  },
  'BRONZE I': {
    tier: 'Bronze',
    ringStyle: 'ring-4 ring-amber-500 shadow-[0_0_22px_rgba(245,158,11,0.75)]',
    divStyle: 'text-amber-300 bg-amber-800/90 border-amber-500/80',
    glowColor: 'rgba(245, 158, 11, 0.65)',
  },

  // SILVER SUB-TIERS (Distinct shades of silver)
  'SILVER III': {
    tier: 'Silver',
    ringStyle: 'ring-4 ring-slate-400/90 shadow-[0_0_16px_rgba(148,163,184,0.65)]',
    divStyle: 'text-slate-300 bg-slate-800/90 border-slate-500/60',
    glowColor: 'rgba(148, 163, 184, 0.45)',
  },
  'SILVER II': {
    tier: 'Silver',
    ringStyle: 'ring-4 ring-zinc-300 shadow-[0_0_22px_rgba(212,212,216,0.78)]',
    divStyle: 'text-zinc-100 bg-zinc-800/90 border-zinc-400/70',
    glowColor: 'rgba(212, 212, 216, 0.6)',
  },
  'SILVER I': {
    tier: 'Silver',
    ringStyle: 'ring-4 ring-white shadow-[0_0_28px_rgba(255,255,255,0.92)] animate-pulse',
    divStyle: 'text-white bg-slate-700/90 border-white/80 shadow-[0_0_10px_rgba(255,255,255,0.3)]',
    glowColor: 'rgba(255, 255, 255, 0.75)',
  },

  // GOLD SUB-TIERS
  'GOLD III': {
    tier: 'Gold',
    ringStyle: 'ring-4 ring-yellow-600/90 shadow-[0_0_18px_rgba(202,138,4,0.6)]',
    divStyle: 'text-yellow-400 bg-yellow-950/90 border-yellow-600/60',
    glowColor: 'rgba(202, 138, 4, 0.5)',
  },
  'GOLD II': {
    tier: 'Gold',
    ringStyle: 'ring-4 ring-yellow-400 shadow-[0_0_24px_rgba(250,204,21,0.8)]',
    divStyle: 'text-yellow-300 bg-yellow-900/90 border-yellow-400/75',
    glowColor: 'rgba(250, 204, 21, 0.65)',
  },
  'GOLD I': {
    tier: 'Gold',
    ringStyle: 'ring-4 ring-amber-300 shadow-[0_0_30px_rgba(252,211,77,0.9)]',
    divStyle: 'text-yellow-100 bg-yellow-800/90 border-yellow-300/80 shadow-[0_0_12px_rgba(250,204,21,0.4)]',
    glowColor: 'rgba(252, 211, 77, 0.8)',
  },

  // PLATINUM SUB-TIERS
  'PLATINUM III': {
    tier: 'Platinum',
    ringStyle: 'ring-4 ring-emerald-600/90 shadow-[0_0_18px_rgba(5,150,105,0.6)]',
    divStyle: 'text-emerald-400 bg-emerald-950/90 border-emerald-600/60',
    glowColor: 'rgba(5, 150, 105, 0.5)',
  },
  'PLATINUM II': {
    tier: 'Platinum',
    ringStyle: 'ring-4 ring-emerald-400 shadow-[0_0_24px_rgba(52,211,153,0.8)]',
    divStyle: 'text-emerald-300 bg-emerald-900/90 border-emerald-400/75',
    glowColor: 'rgba(52, 211, 153, 0.65)',
  },
  'PLATINUM I': {
    tier: 'Platinum',
    ringStyle: 'ring-4 ring-teal-300 shadow-[0_0_30px_rgba(94,234,212,0.9)]',
    divStyle: 'text-teal-100 bg-emerald-800/90 border-teal-300/80 shadow-[0_0_12px_rgba(52,211,153,0.4)]',
    glowColor: 'rgba(94, 234, 212, 0.8)',
  },

  // DIAMOND SUB-TIERS
  'DIAMOND III': {
    tier: 'Diamond',
    ringStyle: 'ring-4 ring-blue-500/90 shadow-[0_0_20px_rgba(59,130,246,0.65)]',
    divStyle: 'text-blue-400 bg-blue-950/90 border-blue-500/60',
    glowColor: 'rgba(59, 130, 246, 0.55)',
  },
  'DIAMOND II': {
    tier: 'Diamond',
    ringStyle: 'ring-4 ring-cyan-400 shadow-[0_0_26px_rgba(34,211,238,0.85)]',
    divStyle: 'text-cyan-300 bg-cyan-950/90 border-cyan-400/75',
    glowColor: 'rgba(34, 211, 238, 0.7)',
  },
  'DIAMOND I': {
    tier: 'Diamond',
    ringStyle: 'ring-4 ring-sky-200 shadow-[0_0_32px_rgba(186,230,253,0.95)]',
    divStyle: 'text-sky-100 bg-sky-900/90 border-sky-300/80 shadow-[0_0_14px_rgba(56,189,248,0.5)]',
    glowColor: 'rgba(186, 230, 253, 0.85)',
  },

  // MASTER SUB-TIERS
  'MASTER II': {
    tier: 'Master',
    ringStyle: 'ring-4 ring-purple-500 shadow-[0_0_26px_rgba(168,85,247,0.8)]',
    divStyle: 'text-purple-300 bg-purple-950/90 border-purple-500/70',
    glowColor: 'rgba(168, 85, 247, 0.65)',
  },
  'MASTER I': {
    tier: 'Master',
    ringStyle: 'ring-4 ring-fuchsia-400 shadow-[0_0_32px_rgba(232,121,249,0.95)] animate-pulse',
    divStyle: 'text-fuchsia-100 bg-purple-900/90 border-fuchsia-400/85 shadow-[0_0_14px_rgba(192,38,211,0.5)]',
    glowColor: 'rgba(232, 121, 249, 0.85)',
  },

  // GRANDMASTER APEX
  'GRANDMASTER APEX': {
    tier: 'Grandmaster',
    ringStyle: 'ring-4 ring-red-500 shadow-[0_0_35px_rgba(239,68,68,0.95)] animate-pulse',
    divStyle: 'text-red-200 bg-red-950/95 border-red-500/90 shadow-[0_0_16px_rgba(239,68,68,0.6)]',
    glowColor: 'rgba(239, 68, 68, 0.9)',
  },
};

export function getDivisionVisuals(rawDivision) {
  if (!rawDivision) return SUBDIVISION_STYLES['BRONZE III'];
  const norm = String(rawDivision).trim().toUpperCase().replace(/_/g, ' ');

  if (SUBDIVISION_STYLES[norm]) {
    return SUBDIVISION_STYLES[norm];
  }

  if (norm.includes('GRANDMASTER')) return SUBDIVISION_STYLES['GRANDMASTER APEX'];
  if (norm.includes('MASTER')) {
    if (norm.includes(' I') || norm.endsWith(' 1')) return SUBDIVISION_STYLES['MASTER I'];
    return SUBDIVISION_STYLES['MASTER II'];
  }
  if (norm.includes('DIAMOND')) {
    if (norm.includes(' I') || norm.endsWith(' 1')) return SUBDIVISION_STYLES['DIAMOND I'];
    if (norm.includes(' II') || norm.endsWith(' 2')) return SUBDIVISION_STYLES['DIAMOND II'];
    return SUBDIVISION_STYLES['DIAMOND III'];
  }
  if (norm.includes('PLATINUM')) {
    if (norm.includes(' I') || norm.endsWith(' 1')) return SUBDIVISION_STYLES['PLATINUM I'];
    if (norm.includes(' II') || norm.endsWith(' 2')) return SUBDIVISION_STYLES['PLATINUM II'];
    return SUBDIVISION_STYLES['PLATINUM III'];
  }
  if (norm.includes('GOLD')) {
    if (norm.includes(' I') || norm.endsWith(' 1')) return SUBDIVISION_STYLES['GOLD I'];
    if (norm.includes(' II') || norm.endsWith(' 2')) return SUBDIVISION_STYLES['GOLD II'];
    return SUBDIVISION_STYLES['GOLD III'];
  }
  if (norm.includes('SILVER')) {
    if (norm.includes(' I') || norm.endsWith(' 1')) return SUBDIVISION_STYLES['SILVER I'];
    if (norm.includes(' II') || norm.endsWith(' 2')) return SUBDIVISION_STYLES['SILVER II'];
    return SUBDIVISION_STYLES['SILVER III'];
  }
  if (norm.includes('BRONZE')) {
    if (norm.includes(' I') || norm.endsWith(' 1')) return SUBDIVISION_STYLES['BRONZE I'];
    if (norm.includes(' II') || norm.endsWith(' 2')) return SUBDIVISION_STYLES['BRONZE II'];
    return SUBDIVISION_STYLES['BRONZE III'];
  }

  return SUBDIVISION_STYLES['BRONZE III'];
}

// Fallback aliases for backward compatibility
const DIVISION_COLORS = {
  GRANDMASTER: SUBDIVISION_STYLES['GRANDMASTER APEX'].divStyle,
  MASTER: SUBDIVISION_STYLES['MASTER II'].divStyle,
  DIAMOND: SUBDIVISION_STYLES['DIAMOND II'].divStyle,
  PLATINUM: SUBDIVISION_STYLES['PLATINUM II'].divStyle,
  GOLD: SUBDIVISION_STYLES['GOLD II'].divStyle,
  SILVER: SUBDIVISION_STYLES['SILVER II'].divStyle,
  BRONZE: SUBDIVISION_STYLES['BRONZE II'].divStyle,
};

const DIVISION_RINGS = {
  GRANDMASTER: SUBDIVISION_STYLES['GRANDMASTER APEX'].ringStyle,
  MASTER: SUBDIVISION_STYLES['MASTER II'].ringStyle,
  DIAMOND: SUBDIVISION_STYLES['DIAMOND II'].ringStyle,
  PLATINUM: SUBDIVISION_STYLES['PLATINUM II'].ringStyle,
  GOLD: SUBDIVISION_STYLES['GOLD II'].ringStyle,
  SILVER: SUBDIVISION_STYLES['SILVER II'].ringStyle,
  BRONZE: SUBDIVISION_STYLES['BRONZE II'].ringStyle,
};

const BANNER_THEMES = {
  orange_cyber: {
    id: 'orange_cyber',
    label: 'Cyberpunk Orange',
    bannerClasses: 'bg-gradient-to-r from-orange-950/90 via-[#141724] to-amber-950/90 border-orange-500/40 shadow-[0_0_40px_rgba(249,115,22,0.15)]',
    accentText: 'text-orange-400',
    accentBg: 'bg-orange-500',
    accentBorder: 'border-orange-500/40 shadow-[0_12px_45px_-10px_rgba(249,115,22,0.3)]',
    cardGradient: 'linear-gradient(180deg, rgba(249, 115, 22, 0.18) 0%, rgba(13, 16, 25, 0.96) 220px, #0b0e17 100%)',
    surfaceStyle: { backgroundColor: 'rgba(249, 115, 22, 0.08)', borderColor: 'rgba(249, 115, 22, 0.25)' },
    accentColor: 'rgb(249, 115, 22)',
    badgeBg: 'bg-orange-500/15 text-orange-400 border-orange-500/30',
    glowColor: 'rgba(249,115,22,0.22)',
    swatch: 'from-orange-500 to-amber-600',
  },
  quantum_neon: {
    id: 'quantum_neon',
    label: 'Quantum Neon',
    bannerClasses: 'bg-gradient-to-r from-cyan-950/90 via-[#0f172a] to-blue-950/90 border-cyan-500/40 shadow-[0_0_40px_rgba(6,182,212,0.15)]',
    accentText: 'text-cyan-400',
    accentBg: 'bg-cyan-500',
    accentBorder: 'border-cyan-500/40 shadow-[0_12px_45px_-10px_rgba(6,182,212,0.3)]',
    cardGradient: 'linear-gradient(180deg, rgba(6, 182, 212, 0.18) 0%, rgba(13, 16, 25, 0.96) 220px, #0b0e17 100%)',
    surfaceStyle: { backgroundColor: 'rgba(6, 182, 212, 0.08)', borderColor: 'rgba(6, 182, 212, 0.25)' },
    accentColor: 'rgb(6, 182, 212)',
    badgeBg: 'bg-cyan-500/15 text-cyan-400 border-cyan-500/30',
    glowColor: 'rgba(6,182,212,0.22)',
    swatch: 'from-cyan-400 to-blue-600',
  },
  galaxy_navy: {
    id: 'galaxy_navy',
    label: 'Galaxy Navy',
    bannerClasses: 'bg-gradient-to-r from-indigo-950/90 via-[#18112e] to-purple-950/90 border-purple-500/40 shadow-[0_0_40px_rgba(168,85,247,0.15)]',
    accentText: 'text-purple-400',
    accentBg: 'bg-purple-500',
    accentBorder: 'border-purple-500/40 shadow-[0_12px_45px_-10px_rgba(168,85,247,0.3)]',
    cardGradient: 'linear-gradient(180deg, rgba(168, 85, 247, 0.18) 0%, rgba(13, 16, 25, 0.96) 220px, #0b0e17 100%)',
    surfaceStyle: { backgroundColor: 'rgba(168, 85, 247, 0.08)', borderColor: 'rgba(168, 85, 247, 0.25)' },
    accentColor: 'rgb(168, 85, 247)',
    badgeBg: 'bg-purple-500/15 text-purple-400 border-purple-500/30',
    glowColor: 'rgba(168,85,247,0.22)',
    swatch: 'from-purple-500 to-indigo-600',
  },
  golden_aureolin: {
    id: 'golden_aureolin',
    label: 'Golden Aureolin',
    bannerClasses: 'bg-gradient-to-r from-amber-950/90 via-[#1f1a10] to-yellow-950/90 border-yellow-500/40 shadow-[0_0_40px_rgba(234,179,8,0.15)]',
    accentText: 'text-yellow-400',
    accentBg: 'bg-yellow-500',
    accentBorder: 'border-yellow-500/40 shadow-[0_12px_45px_-10px_rgba(234,179,8,0.3)]',
    cardGradient: 'linear-gradient(180deg, rgba(234, 179, 8, 0.18) 0%, rgba(13, 16, 25, 0.96) 220px, #0b0e17 100%)',
    surfaceStyle: { backgroundColor: 'rgba(234, 179, 8, 0.08)', borderColor: 'rgba(234, 179, 8, 0.25)' },
    accentColor: 'rgb(234, 179, 8)',
    badgeBg: 'bg-yellow-500/15 text-yellow-400 border-yellow-500/30',
    glowColor: 'rgba(234,179,8,0.22)',
    swatch: 'from-yellow-400 to-amber-600',
  },
};

const ELO_MILESTONES = [
  { rank: 'Silver Challenger', elo: 1350, icon: '🥈', air: 'AIR 15,000 - 35,000' },
  { rank: 'Gold Contender', elo: 1500, icon: '🥇', air: 'AIR 5,000 - 15,000' },
  { rank: 'Platinum Prodigy', elo: 1650, icon: '💎', air: 'AIR 1,500 - 5,000' },
  { rank: 'Diamond Maestro', elo: 1800, icon: '💠', air: 'AIR 250 - 1,500' },
  { rank: 'Master Titan', elo: 1950, icon: '👑', air: 'AIR 50 - 250' },
  { rank: 'Grandmaster Apex', elo: 2100, icon: '🔥', air: 'AIR 1 - 50' },
];

const AVATAR_MAP = {
  atom: '⚛️',
  zap: '⚡',
  rocket: '🚀',
  flame: '🔥',
  shield: '🛡️',
  target: '🎯',
  compass: '🧭',
  brain: '🧠',
  crown: '👑',
  swords: '⚔️',
};

const COLLEGE_PRESETS = [
  'IIT Bombay (Computer Science)',
  'IIT Delhi (Mathematics & Computing)',
  'IIT Madras (Electrical Engineering)',
  'IIT Kanpur (Aerospace Engineering)',
  'IIT Kharagpur (Computer Science)',
  'BITS Pilani (Computer Science)',
  'NIT Trichy (Computer Science)',
];

const EXAM_PRESETS = [
  'JEE Main Jan 2026',
  'JEE Main Apr 2026',
  'JEE Advanced 2026',
  'JEE Main Jan 2027',
];

const TITLE_PRESETS = [
  'JEE Aspirant',
  'Kota Star Batch',
  'Calculus Prodigy',
  'Mechanics Maestro',
  'Organic Alchemist',
  'Olympiad Medalist',
  'Speed Demon',
  '100 Percentiler',
];

export function extractPaletteFromImageUrl(imgUrl) {
  return new Promise((resolve) => {
    if (!imgUrl) return resolve(null);
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d');
        const w = 48;
        const h = 24;
        canvas.width = w;
        canvas.height = h;
        ctx.drawImage(img, 0, 0, w, h);
        const imgData = ctx.getImageData(0, 0, w, h).data;

        let totalR = 0, totalG = 0, totalB = 0, count = 0;
        let vibrantR = 0, vibrantG = 0, vibrantB = 0, maxScore = -1;

        // Sample pixels across image with priority on vibrant saturated tones
        for (let y = 0; y < h; y++) {
          for (let x = 0; x < w; x++) {
            const idx = (y * w + x) * 4;
            const r = imgData[idx];
            const g = imgData[idx + 1];
            const b = imgData[idx + 2];
            const a = imgData[idx + 3];
            if (a < 128) continue;

            totalR += r;
            totalG += g;
            totalB += b;
            count++;

            const max = Math.max(r, g, b);
            const min = Math.min(r, g, b);
            const delta = max - min;
            const sat = max === 0 ? 0 : delta / max;
            const brightness = (r * 299 + g * 587 + b * 114) / 1000;

            if (brightness > 30 && brightness < 240 && sat > 0.15) {
              const posWeight = y >= h * 0.5 ? 1.25 : 1.0;
              const score = sat * posWeight * (1 - Math.abs(brightness - 135) / 150);
              if (score > maxScore) {
                maxScore = score;
                vibrantR = r;
                vibrantG = g;
                vibrantB = b;
              }
            }
          }
        }

        if (count === 0) return resolve(null);

        const r = maxScore > 0 ? vibrantR : Math.round(totalR / count);
        const g = maxScore > 0 ? vibrantG : Math.round(totalG / count);
        const b = maxScore > 0 ? vibrantB : Math.round(totalB / count);

        resolve({
          r,
          g,
          b,
          rgb: `${r}, ${g}, ${b}`,
          cardGradient: `linear-gradient(180deg, rgba(${r}, ${g}, ${b}, 0.22) 0%, rgba(13, 16, 25, 0.96) 240px, #0b0e17 100%)`,
          containerStyle: {
            background: `linear-gradient(180deg, rgba(${r}, ${g}, ${b}, 0.22) 0%, rgba(13, 16, 25, 0.96) 240px, #0b0e17 100%)`,
            borderColor: `rgba(${r}, ${g}, ${b}, 0.45)`,
            boxShadow: `0 16px 50px -10px rgba(${r}, ${g}, ${b}, 0.32)`,
          },
          surfaceStyle: {
            backgroundColor: `rgba(${r}, ${g}, ${b}, 0.08)`,
            borderColor: `rgba(${r}, ${g}, ${b}, 0.25)`,
          },
          accentColor: `rgb(${r}, ${g}, ${b})`,
          glowColor: `rgba(${r}, ${g}, ${b}, 0.25)`,
          bannerVignette: `linear-gradient(to bottom, transparent 30%, rgba(${r}, ${g}, ${b}, 0.25) 75%, rgba(13, 16, 25, 0.98) 100%)`,
        });
      } catch (err) {
        console.warn('Canvas palette extraction error:', err);
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = imgUrl;
  });
}

export default function ProfileView({
  username,
  currentUser,
  onBack,
  onNavigateTab,
  onUpdateUser,
  onStartPreset,
  onSelectTest,
  onViewProfile,
  isActive
}) {
  const targetUsername = username || currentUser?.username;
  const isOwnProfile = !username || (currentUser && username.toLowerCase() === currentUser.username.toLowerCase());

  // Instant prefill from client memory cache or currentUser for 0ms initial load
  const [data, setData] = useState(() => {
    if (!targetUsername) return null;
    const key = targetUsername.toLowerCase();
    const cached = getCachedProfile(key);
    if (cached) return cached;

    if (isOwnProfile && currentUser) {
      return {
        profile: {
          ...currentUser,
          bio: currentUser.bio || 'Aiming for Top 500 AIR. PvP Aspirant.',
          target_college: currentUser.target_college || 'IIT Bombay (Computer Science)',
          target_exam_date: currentUser.target_exam_date || 'JEE Main Jan 2026',
          banner_theme: currentUser.banner_theme || 'orange_cyber',
          avatar_id: currentUser.avatar_id || 'flame',
          title: currentUser.title || 'JEE Aspirant',
        },
        rank_history: [],
        skill_tree: {},
        achievements: [],
        match_history: [],
        test_history: [],
        recent_activity: [],
        chapter_breakdown: []
      };
    }
    return null;
  });
  const [loading, setLoading] = useState(() => !data);
  const [error, setError] = useState(null);
  const [activeSubTab, setActiveSubTab] = useState('overview'); // 'overview', 'skills', 'trophies', 'tests', 'matches'
  const [rankTrack, setRankTrack] = useState('main'); // 'main' | 'advanced'
  const [selectedSubject, setSelectedSubject] = useState('All');
  const [selectedAchFilter, setSelectedAchFilter] = useState('ALL');
  const [inspectorInput, setInspectorInput] = useState('');
  const [copiedLink, setCopiedLink] = useState(false);
  const [editModalOpen, setEditModalOpen] = useState(false);
  const [editForm, setEditForm] = useState({
    target_college: '',
    target_exam_date: '',
    bio: '',
    banner_theme: 'orange_cyber',
    avatar_id: 'default',
    title: 'JEE Aspirant',
    avatar_image_url: null,
    banner_image_url: null,
  });
  const [saving, setSaving] = useState(false);
  const [hoveredPoint, setHoveredPoint] = useState(null);
  const [extractedPalette, setExtractedPalette] = useState(null);

  // Secondary Crop / Pan / Zoom Modal state
  const [cropState, setCropState] = useState({
    isOpen: false,
    type: null, // 'avatar' | 'banner'
    imgElement: null,
    zoom: 1.0,
    panX: 0,
    panY: 0,
  });
  const [cropPreview, setCropPreview] = useState(null);

  // Real-time crop preview calculation
  useEffect(() => {
    if (!cropState.isOpen || !cropState.imgElement) {
      setCropPreview(null);
      return;
    }
    try {
      if (cropState.type === 'avatar') {
        const res = cropAndCompressAvatar(cropState.imgElement, {
          zoom: cropState.zoom,
          panX: cropState.panX,
          panY: cropState.panY,
        });
        setCropPreview(res);
      } else {
        const res = cropAndCompressBanner(cropState.imgElement, {
          zoom: cropState.zoom,
          panX: cropState.panX,
          panY: cropState.panY,
        });
        setCropPreview(res);
      }
    } catch (err) {
      console.error('Failed to generate crop preview:', err);
    }
  }, [cropState.isOpen, cropState.imgElement, cropState.zoom, cropState.panX, cropState.panY, cropState.type]);

  const handleFileSelect = async (e, type) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const loaded = await loadImageFromFile(file);
      setCropState({
        isOpen: true,
        type,
        imgElement: loaded.img,
        zoom: 1.0,
        panX: 0,
        panY: 0,
      });
    } catch (err) {
      alert(err.message || 'Failed to read image file.');
    } finally {
      e.target.value = '';
    }
  };

  const handleApplyCrop = () => {
    if (!cropPreview?.dataUrl) return;
    if (cropState.type === 'avatar') {
      setEditForm((prev) => ({ ...prev, avatar_image_url: cropPreview.dataUrl }));
    } else {
      setEditForm((prev) => ({ ...prev, banner_image_url: cropPreview.dataUrl }));
    }
    setCropState({
      isOpen: false,
      type: null,
      imgElement: null,
      zoom: 1.0,
      panX: 0,
      panY: 0,
    });
  };

  const fetchProfile = (force = false) => {
    if (targetUsername) {
      if (!data?.profile || data.profile.username?.toLowerCase() !== targetUsername.toLowerCase()) {
        setLoading(true);
      }
      setError(null);
      api.leaderboards.getProfile(targetUsername, force)
        .then((res) => {
          setData(res);
          setCachedProfile(targetUsername, res);
          setLoading(false);
          if (res?.profile) {
            setEditForm({
              target_college: res.profile.target_college || 'IIT Bombay (Computer Science)',
              target_exam_date: res.profile.target_exam_date || 'JEE Main Jan 2026',
              bio: res.profile.bio || 'Aiming for Top 500 AIR. PvP Aspirant.',
              banner_theme: res.profile.banner_theme || 'orange_cyber',
              avatar_id: res.profile.avatar_id || 'flame',
              title: res.profile.title || 'JEE Aspirant',
              avatar_image_url: res.profile.avatar_image_url || null,
              banner_image_url: res.profile.banner_image_url || null,
            });
          }
        })
        .catch((err) => {
          console.error('Failed to load profile:', err);
          setError(err?.message || 'Failed to load aspirant profile');
          setLoading(false);
        });
    }
  };

  useEffect(() => {
    if (isActive !== false) {
      fetchProfile();
    }
  }, [targetUsername, isActive, currentUser?.overall_elo, currentUser?.total_solved]);

  useEffect(() => {
    const handleUserUpdated = (e) => {
      if (e?.detail) {
        setData((prev) => {
          if (!prev) return prev;
          const updatedProfile = {
            ...prev.profile,
            ...e.detail,
            learnt_chapters: Array.isArray(e.detail.learnt_chapters) ? e.detail.learnt_chapters : prev.profile?.learnt_chapters,
          };
          return { ...prev, profile: updatedProfile };
        });
      }
      if (isActive !== false) {
        fetchProfile(true);
      }
    };
    window.addEventListener('jee_user_updated', handleUserUpdated);
    return () => window.removeEventListener('jee_user_updated', handleUserUpdated);
  }, [targetUsername, isActive]);

  useEffect(() => {
    let isMounted = true;
    if (data?.profile?.banner_image_url) {
      extractPaletteFromImageUrl(data.profile.banner_image_url).then((pal) => {
        if (isMounted) setExtractedPalette(pal);
      });
    } else {
      setExtractedPalette(null);
    }
    return () => {
      isMounted = false;
    };
  }, [data?.profile?.banner_image_url]);

  if (error && !data) {
    return (
      <div className="max-w-md mx-auto px-4 py-24 text-center space-y-4">
        <div className="w-14 h-14 rounded-2xl bg-rose-500/10 border border-rose-500/30 flex items-center justify-center text-rose-400 mx-auto">
          <AlertTriangle className="w-7 h-7" />
        </div>
        <h3 className="text-lg font-black text-white">Failed to Load Aspirant Dossier</h3>
        <p className="text-xs text-slate-400 max-w-sm mx-auto leading-relaxed">{error}</p>
        <button
          onClick={() => fetchProfile(true)}
          className="px-5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-bold text-xs transition cursor-pointer inline-flex items-center gap-2 shadow-lg shadow-orange-950/40"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Retry Connection</span>
        </button>
      </div>
    );
  }

  if (loading && !data) {
    return (
      <div className="max-w-6xl mx-auto px-4 py-24 text-center">
        <RefreshCw className="w-10 h-10 animate-spin text-orange-400 mx-auto mb-4" />
        <p className="text-base text-slate-300 font-mono tracking-wide">Retrieving Aspirant Dossier & Skill Matrix...</p>
      </div>
    );
  }

  const p = data.profile;
  const mainDossier = p.jee_main_dossier || p.air_meta?.jee_main || {
    is_calibrated: Boolean(p.full_mocks_count > 0 && p.predicted_air),
    predicted_air: p.predicted_air,
    predicted_air_formatted: p.predicted_air_formatted || (p.predicted_air ? `AIR ${p.predicted_air.toLocaleString()}` : 'Requires Full Mock'),
    predicted_air_range: p.predicted_air_range || 'Uncalibrated (0 Mocks Completed)',
    predicted_percentile: p.predicted_percentile,
    predicted_jee_main_marks: p.predicted_jee_main_marks,
    mocks_count: p.full_mocks_count || 0,
    confidence_label: p.air_confidence_label || 'Awaiting Full Mock',
    admissibility: p.college_admissibility || [],
    bottlenecks: p.air_bottlenecks || [],
    considered_mocks: p.air_meta?.jee_main?.considered_mocks || p.air_meta?.considered_mocks || []
  };

  const advDossier = p.jee_advanced_dossier || p.air_meta?.jee_advanced || {
    is_calibrated: false,
    predicted_crl: null,
    predicted_crl_formatted: 'Requires Advanced Mock',
    predicted_crl_range: 'Uncalibrated (0 Advanced Mocks Taken)',
    predicted_percentage: null,
    predicted_advanced_marks: null,
    crl_status: 'Awaiting Advanced Mock Calibration',
    is_cutoff_cleared: false,
    subject_cutoffs: { physics: { pct: 0, cleared: false }, chemistry: { pct: 0, cleared: false }, mathematics: { pct: 0, cleared: false } },
    mocks_count: 0,
    confidence_label: 'Awaiting Advanced Mock',
    admissibility: [],
    bottlenecks: [],
    considered_mocks: p.air_meta?.jee_advanced?.considered_mocks || []
  };

  const theme = BANNER_THEMES[p.banner_theme] || BANNER_THEMES.orange_cyber;
  const divVisuals = getDivisionVisuals(p.current_division);
  const divStyle = divVisuals.divStyle;
  const ringStyle = divVisuals.ringStyle;
  const presence = formatLastOnline(p.last_active, p.is_online);

  const defaultRgb = theme.accentColor?.replace(/[^\d,]/g, '') || '249, 115, 22';
  const cardTheme = (p.banner_image_url && extractedPalette)
    ? extractedPalette
    : {
        cardGradient: theme.cardGradient,
        containerStyle: {
          background: theme.cardGradient,
          borderColor: `rgba(${defaultRgb}, 0.45)`,
          boxShadow: `0 16px 50px -10px rgba(${defaultRgb}, 0.3)`,
        },
        surfaceStyle: theme.surfaceStyle,
        accentColor: theme.accentColor,
        glowColor: theme.glowColor,
        bannerVignette: `linear-gradient(to bottom, transparent 30%, rgba(${defaultRgb}, 0.25) 75%, rgba(13, 16, 25, 0.98) 100%)`,
      };

  // Next Milestone Logic
  const currentElo = Math.round(p.overall_elo || 1200);
  const nextMilestone = ELO_MILESTONES.find((m) => m.elo > currentElo) || ELO_MILESTONES[ELO_MILESTONES.length - 1];
  const prevMilestoneElo = currentElo > 1200
    ? (ELO_MILESTONES.slice().reverse().find((m) => m.elo <= currentElo)?.elo || 1200)
    : 1100;
  const milestoneRange = Math.max(50, nextMilestone.elo - prevMilestoneElo);
  const milestoneProgress = Math.min(100, Math.max(5, Math.round(((currentElo - prevMilestoneElo) / milestoneRange) * 100)));
  const eloDeltaNeeded = Math.max(0, nextMilestone.elo - currentElo);

  // Pinned Badges calculation
  const pinnedIds = p.pinned_badges || [];
  const pinnedBadges = (data.achievements || []).filter((ach) => pinnedIds.includes(ach.id));

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await api.leaderboards.updateProfile(editForm);
      setData((prev) => ({ ...prev, profile: updated }));
      if (onUpdateUser) {
        onUpdateUser(updated);
      }
      setEditModalOpen(false);
    } catch (err) {
      alert(err.message || 'Failed to update profile passport.');
    } finally {
      setSaving(false);
    }
  };

  const handleTogglePinBadge = async (badgeId) => {
    if (!isOwnProfile) return;
    let newPinned = [...(p.pinned_badges || [])];
    if (newPinned.includes(badgeId)) {
      newPinned = newPinned.filter((id) => id !== badgeId);
    } else {
      if (newPinned.length >= 3) {
        alert('You can pin up to 3 badges on your Passport banner. Please unpin one first.');
        return;
      }
      newPinned.push(badgeId);
    }

    try {
      const updated = await api.leaderboards.updateProfile({ pinned_badges: newPinned });
      setData((prev) => ({ ...prev, profile: updated }));
      if (onUpdateUser) onUpdateUser(updated);
    } catch (err) {
      console.error('Failed to update pinned badges:', err);
    }
  };

  // SVG AIR Trajectory Calculation
  const historyPoints = data.rank_history || [];
  const svgWidth = 620;
  const svgHeight = 220;
  const paddingX = 45;
  const paddingY = 35;

  const eloValues = historyPoints.map((h) => h.overall_elo);
  const minElo = Math.max(900, Math.min(...eloValues, 1200) - 60);
  const maxElo = Math.max(2200, Math.max(...eloValues, 1500) + 60);

  const coords = historyPoints.map((pt, idx) => {
    const x = paddingX + (idx / Math.max(1, historyPoints.length - 1)) * (svgWidth - 2 * paddingX);
    const y = svgHeight - paddingY - ((pt.overall_elo - minElo) / (maxElo - minElo)) * (svgHeight - 2 * paddingY);
    return { ...pt, x, y };
  });

  const pathD = coords.length > 0
    ? `M ${coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' L ')}`
    : '';

  const areaD = coords.length > 0
    ? `${pathD} L ${coords[coords.length - 1].x.toFixed(1)},${svgHeight - paddingY} L ${coords[0].x.toFixed(1)},${svgHeight - paddingY} Z`
    : '';

  // Skill Tree filter
  const skillTree = data.skill_tree?.tree || {};
  const subjectsToDisplay = selectedSubject === 'All'
    ? Object.keys(skillTree)
    : [selectedSubject];

  return (
    <div className="max-w-6xl mx-auto px-4 py-8 page-transition pb-24">
      {/* Public Dossier Inspector Bar & Browser Search Control */}
      <div className="mb-6 flex flex-col md:flex-row items-stretch md:items-center justify-between gap-4 bg-[#1a1f2e] border border-orange-500/30 p-4 rounded-2xl shadow-lg">
        <div className="flex items-center gap-3">
          {onBack ? (
            <button
              onClick={onBack}
              className="inline-flex items-center gap-2 text-xs font-bold text-white hover:text-orange-400 bg-orange-500/20 hover:bg-orange-500/30 border border-orange-500/40 px-3.5 py-2 rounded-xl transition cursor-pointer shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5 text-orange-400" />
              <span>{isOwnProfile ? 'Back' : 'Back to My Profile'}</span>
            </button>
          ) : null}
          <div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-black uppercase font-mono text-orange-400 flex items-center gap-1.5">
                <Eye className="w-3.5 h-3.5" />
                <span>{isOwnProfile ? 'Your Aspirant Dossier' : `Inspecting Candidate: @${p.username}`}</span>
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              {isOwnProfile
                ? 'Your verified examination dossier, skill radar, test histories, and trophies.'
                : `Viewing public statistics, examination papers, skill tree, and battle logs for ${p.username}.`}
            </p>
          </div>
        </div>

        {/* Browser Inspector & Quick Share Tool */}
        <div className="flex items-center gap-2 self-end md:self-auto w-full md:w-auto">
          {/* In-Browser Profile Search Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (inspectorInput.trim() && onViewProfile) {
                onViewProfile(inspectorInput.trim());
                setInspectorInput('');
              }
            }}
            className="relative flex-1 md:w-56"
          >
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={inspectorInput}
              onChange={(e) => setInspectorInput(e.target.value)}
              placeholder="Search candidate username..."
              className="w-full pl-8 pr-14 py-1.5 bg-[#121622] border border-white/10 rounded-xl text-xs text-white placeholder-slate-500 focus:outline-none focus:border-orange-500 font-mono"
            />
            <button
              type="submit"
              disabled={!inspectorInput.trim()}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 px-2 py-0.5 rounded-lg bg-orange-500 hover:bg-orange-600 disabled:opacity-30 text-[10px] font-bold text-white transition cursor-pointer"
            >
              Inspect
            </button>
          </form>

          {/* Copy Profile Link Button */}
          <button
            onClick={() => {
              try {
                const url = `${window.location.origin}${window.location.pathname}?profile=${encodeURIComponent(p.username)}`;
                navigator.clipboard.writeText(url);
                setCopiedLink(true);
                setTimeout(() => setCopiedLink(false), 2500);
              } catch (_) {}
            }}
            title="Copy shareable browser link to this profile"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-xs font-bold text-slate-300 hover:text-white transition cursor-pointer shrink-0"
          >
            {copiedLink ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-400">Copied!</span>
              </>
            ) : (
              <>
                <Share2 className="w-3.5 h-3.5 text-orange-400" />
                <span>Share URL</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* =========================================================================
          HERO ASPIRANT PASSPORT BANNER (THEMEABLE & CUSTOMIZABLE)
          ========================================================================= */}
      <div
        className={`relative rounded-3xl border mb-8 overflow-hidden transition-all duration-500 shadow-2xl ${cardTheme.containerClass || ''}`}
        style={cardTheme.containerStyle}
      >
        {/* Dedicated Panoramic Hero Banner Header */}
        <div className="relative h-44 sm:h-52 w-full overflow-hidden bg-[#141724]">
          {p.banner_image_url ? (
            <>
              <img
                src={p.banner_image_url}
                alt="Aspirant Banner"
                className="w-full h-full object-cover select-none"
              />
              {/* Subtle bottom vignette to blend smoothly into passport card */}
              <div
                className="absolute inset-0 pointer-events-none transition-all duration-500"
                style={{ background: cardTheme.bannerVignette }}
              />
            </>
          ) : (
            <div className={`w-full h-full relative ${theme.bannerClasses}`}>
              {/* Cyber Ambient Glowing Orbs */}
              <div
                className="absolute -top-16 -right-16 w-80 h-80 rounded-full blur-3xl pointer-events-none opacity-60"
                style={{ background: theme.glowColor }}
              />
              <div
                className="absolute -bottom-16 -left-16 w-80 h-80 rounded-full blur-3xl pointer-events-none opacity-60"
                style={{ background: theme.glowColor }}
              />
              <div className="absolute inset-0 bg-gradient-to-t from-[#0d1019] via-transparent to-black/25 pointer-events-none" />
            </div>
          )}

          {/* Quick "Change Banner" / "Customize Banner" pill button for profile owner in top-right */}
          {isOwnProfile && (
            <div className="absolute top-3.5 right-3.5 z-20">
              <button
                type="button"
                onClick={() => setEditModalOpen(true)}
                className="px-3 py-1.5 rounded-xl bg-black/60 hover:bg-black/85 backdrop-blur-md border border-white/20 hover:border-white/50 text-white text-xs font-bold transition flex items-center gap-1.5 shadow-xl cursor-pointer group"
                title="Customize banner or upload panoramic photo"
              >
                <ImageIcon className="w-3.5 h-3.5 group-hover:scale-110 transition-transform" style={{ color: cardTheme.accentColor }} />
                <span>{p.banner_image_url ? 'Change Banner' : 'Customize Banner'}</span>
              </button>
            </div>
          )}
        </div>

        {/* Passport Body: Avatar overlapping banner bottom + Profile Credentials */}
        <div className="px-6 sm:px-8 pb-6 sm:pb-8 pt-0 relative z-10">
          <div className="flex flex-col lg:flex-row items-center lg:items-start gap-6 sm:gap-8 justify-between">
            {/* Left Block: Avatar + Name + Identity Details */}
            <div className="flex flex-col sm:flex-row items-center sm:items-start gap-6 flex-1 text-center sm:text-left -mt-12 sm:-mt-14 relative z-10">
              {/* Avatar with Division Aura Ring */}
              <div className="relative group shrink-0">
                <div className={`w-24 h-24 sm:w-28 sm:h-28 rounded-3xl bg-[#121622] overflow-hidden flex items-center justify-center text-5xl sm:text-6xl shadow-2xl transition-all duration-300 group-hover:scale-105 ${ringStyle} border-4 border-[#0b0e17]`}>
                  {p.avatar_image_url ? (
                    <img
                      src={p.avatar_image_url}
                      alt={p.username}
                      className="w-full h-full object-cover rounded-2xl"
                    />
                  ) : (
                    <span>{AVATAR_MAP[p.avatar_id] || '🔥'}</span>
                  )}
                </div>
                {/* Online/Offline presence dot */}
                <span 
                  className={`absolute -top-1 -right-1 w-4 h-4 rounded-full border-2 border-[#121622] ${presence.isOnline ? 'bg-emerald-400 ring-2 ring-emerald-500/50 animate-pulse' : 'bg-slate-500'}`}
                  title={presence.detail}
                />
                <div className={`absolute -bottom-2.5 left-1/2 -translate-x-1/2 text-[9px] font-black uppercase px-2.5 py-0.5 rounded-full border shadow-md whitespace-nowrap transition-all duration-300 ${divStyle}`}>
                  {p.current_division}
                </div>
              </div>

              {/* Profile Credentials */}
              <div className="flex-1 min-w-0 pt-2 sm:pt-4">
              <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2.5 mb-1.5">
                <h1 className="text-2xl sm:text-3xl font-black text-white tracking-tight truncate">
                  {p.username}
                </h1>
                <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-white/10 text-slate-200 border border-white/15">
                  {p.title || 'JEE Aspirant'}
                </span>

                {/* Real-time Presence & Last Online IST Badge */}
                <div 
                  className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[11px] font-mono font-bold ${
                    presence.isOnline
                      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40 shadow-sm shadow-emerald-500/20'
                      : 'bg-black/40 text-slate-300 border-white/15'
                  }`}
                  title={presence.detail}
                >
                  <span className={`w-2 h-2 rounded-full ${presence.isOnline ? 'bg-emerald-400 animate-pulse' : 'bg-slate-400'}`} />
                  <span>{presence.badgeText}</span>
                </div>

                {isOwnProfile && (
                  <button
                    onClick={() => setEditModalOpen(true)}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-xl bg-white/10 hover:bg-white/20 text-slate-200 border border-white/20 transition cursor-pointer ml-1"
                    title="Customize Aspirant Passport"
                  >
                    <Edit3 className="w-3.5 h-3.5" style={{ color: cardTheme.accentColor }} />
                    <span>Edit Passport</span>
                  </button>
                )}
              </div>

              {/* Target College & Target Exam Pills */}
              <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2 mt-2">
                <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-black/40 border border-white/10 text-xs font-semibold text-slate-200">
                  <GraduationCap className="w-3.5 h-3.5 shrink-0" style={{ color: cardTheme.accentColor }} />
                  <span className="truncate max-w-[240px]">{p.target_college || 'IIT Bombay (Computer Science)'}</span>
                </div>
                <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-black/40 border border-white/10 text-xs font-semibold text-slate-200">
                  <Calendar className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                  <span>{p.target_exam_date || 'JEE Main Jan 2026'}</span>
                </div>
              </div>

              {/* Bio / Aspirant Motto */}
              <p className="text-xs sm:text-sm text-slate-300 mt-3 font-medium max-w-xl italic">
                "{p.bio || 'Aiming for Top 500 AIR. PvP Aspirant.'}"
              </p>

              {/* Featured Pinned Badges Shelf */}
              <div className="mt-4 flex flex-wrap items-center justify-center sm:justify-start gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mr-1 flex items-center gap-1">
                  <Pin className="w-3 h-3 text-amber-400" />
                  <span>Showcase:</span>
                </span>
                {pinnedBadges.length > 0 ? (
                  pinnedBadges.map((badge) => (
                    <div
                      key={badge.id}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-black/50 border border-amber-500/30 text-xs text-amber-300 shadow-sm"
                      title={badge.description}
                    >
                      <span className="text-sm">{badge.icon}</span>
                      <span className="font-bold">{badge.title}</span>
                    </div>
                  ))
                ) : (
                  <span className="text-xs text-slate-400 italic">No badges pinned yet</span>
                )}

                {isOwnProfile && (
                  <button
                    onClick={() => setActiveSubTab('trophies')}
                    className="text-[11px] underline font-semibold ml-1 cursor-pointer transition-colors"
                    style={{ color: cardTheme.accentColor }}
                  >
                    Manage Badges
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Right Block: Predicted AIR & Medals Shelf */}
          <div className="flex flex-col sm:flex-row lg:flex-col items-center lg:items-end gap-3.5 shrink-0 w-full sm:w-auto">
            {/* Predicted AIR / CRL Dual Pill & Data-Driven Metrics */}
            <div
              className="w-full sm:w-auto rounded-2xl p-3.5 shadow-xl text-left max-w-md border transition-all duration-500"
              style={cardTheme.surfaceStyle}
            >
              <div className="flex items-center justify-between gap-2 mb-2 pb-1.5 border-b border-white/10">
                <span className="text-[10px] uppercase font-bold text-slate-400 flex items-center gap-1">
                  <Target className="w-3.5 h-3.5" style={{ color: cardTheme.accentColor }} />
                  <span>Dual Track Rank Forecast</span>
                </span>
                <span className="text-[9px] font-mono font-bold text-slate-400">
                  NTA & IIT CRL
                </span>
              </div>

              {/* Dual Cards Grid */}
              <div className="grid grid-cols-2 gap-2">
                {/* JEE Main Chip */}
                <button
                  type="button"
                  onClick={() => setRankTrack('main')}
                  className={`p-2.5 rounded-xl border text-left transition cursor-pointer ${
                    rankTrack === 'main'
                      ? 'bg-orange-500/15 border-orange-500/50 shadow-md shadow-orange-950/40'
                      : 'bg-black/30 border-white/5 hover:border-orange-500/30'
                  }`}
                  title="View JEE Main AIR & NTA Percentile"
                >
                  <div className="flex items-center justify-between mb-0.5">
                    <span className="text-[9px] font-black uppercase tracking-wider text-orange-400">JEE Main</span>
                    {mainDossier?.is_calibrated && (
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                    )}
                  </div>
                  <span className="text-xs sm:text-sm font-black font-mono text-orange-200 block truncate">
                    {mainDossier?.is_calibrated ? mainDossier.predicted_air_formatted : 'Requires Mock'}
                  </span>
                  <span className="text-[10px] font-mono text-slate-400 block truncate mt-0.5">
                    {mainDossier?.is_calibrated
                      ? `${mainDossier.predicted_percentile}%ile • ${mainDossier.predicted_jee_main_marks}/300`
                      : '0 CBT Mocks'}
                  </span>
                </button>

                {/* JEE Advanced Chip */}
                <button
                  type="button"
                  onClick={() => setRankTrack('advanced')}
                  className={`p-2.5 rounded-xl border text-left transition cursor-pointer ${
                    rankTrack === 'advanced'
                      ? 'bg-purple-500/15 border-purple-500/50 shadow-md shadow-purple-950/40'
                      : 'bg-black/30 border-white/5 hover:border-purple-500/30'
                  }`}
                  title="View JEE Advanced IIT CRL & Cutoffs"
                >
                  <div className="flex items-center justify-between mb-0.5">
                    <span className="text-[9px] font-black uppercase tracking-wider text-purple-400">JEE Advanced</span>
                    {advDossier?.is_calibrated && (
                      <span className={`w-1.5 h-1.5 rounded-full ${advDossier.is_cutoff_cleared ? 'bg-emerald-400' : 'bg-red-400'}`} />
                    )}
                  </div>
                  <span className="text-xs sm:text-sm font-black font-mono text-purple-200 block truncate">
                    {advDossier?.is_calibrated ? advDossier.predicted_crl_formatted : 'Requires Mock'}
                  </span>
                  <span className="text-[10px] font-mono text-slate-400 block truncate mt-0.5">
                    {advDossier?.is_calibrated
                      ? `${advDossier.predicted_percentage}% • ${advDossier.predicted_advanced_marks}/360`
                      : '0 Adv Mocks'}
                  </span>
                </button>
              </div>

              {/* Syllabus Breadth Mini Progress Bar */}
              <div className="mt-3 pt-2.5 border-t border-white/10 text-left">
                <div className="flex justify-between items-center text-[10px] text-slate-300 font-mono mb-1">
                  <span className="text-slate-400 flex items-center gap-1">
                    <BookOpen className="w-3 h-3 text-cyan-400" />
                    <span>Syllabus Breadth:</span>
                  </span>
                  <span className="font-bold text-white">
                    {p.active_chapters_count || 0}/{p.total_syllabus_chapters || 92} Chapters ({p.syllabus_coverage_percent || 0}%)
                  </span>
                </div>
                <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-orange-500 via-amber-400 to-emerald-400 transition-all duration-500"
                    style={{ width: `${Math.min(100, Math.max(3, p.syllabus_coverage_percent || 0))}%` }}
                  />
                </div>
              </div>

              {p.air_gate_reason && (
                <div className="mt-2.5 text-[10.5px] text-amber-300/90 text-left bg-amber-500/10 border border-amber-500/25 px-2.5 py-1.5 rounded-xl leading-relaxed flex items-start gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                  <span><strong>Roadmap Gate:</strong> {p.air_gate_reason}</span>
                </div>
              )}
            </div>

            {/* Medals & Streak Trophy Rack */}
            <div className="flex items-center justify-center gap-3 sm:gap-4 bg-black/40 px-4 py-2.5 rounded-2xl border border-white/10 w-full sm:w-auto">
              <div className="text-center px-1">
                <span className="text-base block">🥇</span>
                <span className="text-xs font-mono font-bold text-white">{p.gold_medals || 0}</span>
                <span className="text-[9px] text-slate-400 uppercase block">Gold</span>
              </div>
              <div className="text-center px-1 border-l border-white/10">
                <span className="text-base block">🥈</span>
                <span className="text-xs font-mono font-bold text-white">{p.silver_medals || 0}</span>
                <span className="text-[9px] text-slate-400 uppercase block">Silver</span>
              </div>
              <div className="text-center px-1 border-l border-white/10">
                <span className="text-base block">🥉</span>
                <span className="text-xs font-mono font-bold text-white">{p.bronze_medals || 0}</span>
                <span className="text-[9px] text-slate-400 uppercase block">Bronze</span>
              </div>
              <div className="text-center px-1 border-l border-white/10">
                <span className="text-base block">🔥</span>
                <span className="text-xs font-mono font-bold text-orange-400">{p.current_streak || 0}d</span>
                <span className="text-[9px] text-slate-400 uppercase block">Streak</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

      {/* =========================================================================
          DOSSIER 5-TAB NAVIGATION BAR
          ========================================================================= */}
      <div className="flex items-center gap-2 border-b border-white/10 mb-8 overflow-x-auto pb-1 scrollbar-none">
        <button
          onClick={() => setActiveSubTab('overview')}
          className={`flex items-center gap-2 px-5 py-3 rounded-2xl text-sm font-bold transition whitespace-nowrap cursor-pointer ${
            activeSubTab === 'overview'
              ? 'bg-orange-500 text-white shadow-lg shadow-orange-500/20'
              : 'text-slate-400 hover:text-white hover:bg-white/5'
          }`}
        >
          <BarChart2 className="w-4 h-4" />
          <span>Overview & Passport</span>
        </button>

        <button
          onClick={() => setActiveSubTab('skills')}
          className={`flex items-center gap-2 px-5 py-3 rounded-2xl text-sm font-bold transition whitespace-nowrap cursor-pointer ${
            activeSubTab === 'skills'
              ? 'bg-orange-500 text-white shadow-lg shadow-orange-500/20'
              : 'text-slate-400 hover:text-white hover:bg-white/5'
          }`}
        >
          <BookOpen className="w-4 h-4" />
          <span>Syllabus Skill Tree</span>
          <span className="text-[10px] font-extrabold px-2 py-0.5 rounded-full bg-black/40 border border-white/20">
            {data.skill_tree?.total_mastered || 0}/{data.skill_tree?.total_chapters || p.total_syllabus_chapters || 92}
          </span>
        </button>

        <button
          onClick={() => setActiveSubTab('trophies')}
          className={`flex items-center gap-2 px-5 py-3 rounded-2xl text-sm font-bold transition whitespace-nowrap cursor-pointer ${
            activeSubTab === 'trophies'
              ? 'bg-orange-500 text-white shadow-lg shadow-orange-500/20'
              : 'text-slate-400 hover:text-white hover:bg-white/5'
          }`}
        >
          <Award className="w-4 h-4" />
          <span>Trophies & Badges</span>
          <span className="text-[10px] font-extrabold px-2 py-0.5 rounded-full bg-black/40 border border-white/20">
            {(data.achievements || []).filter((a) => a.is_unlocked).length}/{(data.achievements || []).length}
          </span>
        </button>

        {isOwnProfile && (
          <button
            onClick={() => setActiveSubTab('tests')}
            className={`flex items-center gap-2 px-5 py-3 rounded-2xl text-sm font-bold transition whitespace-nowrap cursor-pointer ${
              activeSubTab === 'tests'
                ? 'bg-orange-500 text-white shadow-lg shadow-orange-500/20'
                : 'text-slate-400 hover:text-white hover:bg-white/5'
            }`}
          >
            <FileText className="w-4 h-4" />
            <span>Mock Tests & Papers</span>
            <span className="text-[10px] font-extrabold px-2 py-0.5 rounded-full bg-black/40 border border-white/20">
              {(data.test_history || []).length}
            </span>
          </button>
        )}

        <button
          onClick={() => setActiveSubTab('matches')}
          className={`flex items-center gap-2 px-5 py-3 rounded-2xl text-sm font-bold transition whitespace-nowrap cursor-pointer ${
            activeSubTab === 'matches'
              ? 'bg-orange-500 text-white shadow-lg shadow-orange-500/20'
              : 'text-slate-400 hover:text-white hover:bg-white/5'
          }`}
        >
          <Swords className="w-4 h-4" />
          <span>Battle Log & History</span>
          <span className="text-[10px] font-extrabold px-2 py-0.5 rounded-full bg-black/40 border border-white/20">
            {(data.match_history || []).length}
          </span>
        </button>
      </div>

      {/* =========================================================================
          TAB 1: OVERVIEW & PASSPORT (AIR TRAJECTORY & RADARS)
          ========================================================================= */}
      {activeSubTab === 'overview' && (
        <div className="space-y-8 animate-fadeIn">
          {/* Aspirant Growth Triad Matrix */}
          <GrowthTriadRadar
            growthTriad={p.growth_triad || data.user?.growth_triad}
            user={p}
            compact={false}
            onNavigateTab={onNavigateTab}
          />

          {/* Quad Metric Stats Grid */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-[#161a24] border border-white/10 rounded-2xl p-5 shadow-lg relative overflow-hidden">
              <div className="absolute top-0 right-0 w-24 h-24 bg-orange-500/5 rounded-full blur-xl -z-10" />
              <span className="text-[11px] uppercase font-bold text-slate-400 block mb-1">Overall Elo Rating</span>
              <div className="flex items-baseline gap-2">
                <span className="text-3xl font-black font-mono text-orange-400">{Math.round(p.overall_elo)}</span>
                <span className="text-xs font-semibold text-slate-400 font-mono">pts</span>
              </div>
              <span className="text-[11px] text-slate-400 mt-2 block">
                Peak: <strong className="text-slate-200">{Math.max(Math.round(p.overall_elo), 1200)}</strong>
              </span>
            </div>

            <div className="bg-[#161a24] border border-white/10 rounded-2xl p-5 shadow-lg relative overflow-hidden">
              <div className="absolute top-0 right-0 w-24 h-24 bg-blue-500/5 rounded-full blur-xl -z-10" />
              <span className="text-[11px] uppercase font-bold text-slate-400 block mb-1">Questions Solved</span>
              <div className="flex items-baseline gap-2">
                <span className="text-3xl font-black font-mono text-white">{p.total_solved || 0}</span>
                <span className="text-xs font-semibold text-slate-400">total</span>
              </div>
              <span className="text-[11px] text-slate-400 mt-2 block">
                Correct: <strong className="text-emerald-400">{p.total_correct || 0}</strong>
              </span>
            </div>

            <div className="bg-[#161a24] border border-white/10 rounded-2xl p-5 shadow-lg relative overflow-hidden">
              <div className="absolute top-0 right-0 w-24 h-24 bg-emerald-500/5 rounded-full blur-xl -z-10" />
              <span className="text-[11px] uppercase font-bold text-slate-400 block mb-1">Combat Accuracy</span>
              <div className="flex items-baseline gap-2">
                <span className="text-3xl font-black font-mono text-emerald-400">{p.accuracy_percentage || 0}%</span>
              </div>
              <span className="text-[11px] text-slate-400 mt-2 block">
                Speed: Top <strong className="text-cyan-400">{p.speed_percentile || 50}%</strong> percentile
              </span>
            </div>

            <div className="bg-[#161a24] border border-white/10 rounded-2xl p-5 shadow-lg relative overflow-hidden">
              <div className="absolute top-0 right-0 w-24 h-24 bg-amber-500/5 rounded-full blur-xl -z-10" />
              <span className="text-[11px] uppercase font-bold text-slate-400 block mb-1">Weekly Rank Points</span>
              <div className="flex items-baseline gap-2">
                <span className="text-3xl font-black font-mono text-amber-400">{p.weekly_rp || 0}</span>
                <span className="text-xs font-semibold text-slate-400 font-mono">RP</span>
              </div>
              <span className="text-[11px] text-slate-400 mt-2 block">
                Resets every Monday 05:29 AM IST (Weekly Reset)
              </span>
            </div>
          </div>

          {/* Next Milestone & Interactive AIR Trajectory Section */}
          <div className="bg-[#161a24] border border-white/10 rounded-3xl p-6 sm:p-8 shadow-xl">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
              <div>
                <h3 className="text-lg font-bold text-white flex items-center gap-2">
                  <TrendingUp className="w-5 h-5 text-orange-400" />
                  <span>Predicted AIR Trajectory & Progression</span>
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  Historical competitive rating curve mapped against predicted All India Rank percentiles.
                </p>
              </div>

              {/* Milestone Progress Chip */}
              <div className="bg-[#10141f] border border-white/10 px-4 py-2.5 rounded-2xl flex items-center gap-3">
                <span className="text-2xl">{nextMilestone.icon}</span>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-slate-400">Next Milestone:</span>
                    <span className="text-xs font-bold text-white">{nextMilestone.rank}</span>
                  </div>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span className="text-xs font-mono font-bold text-orange-400">
                      {eloDeltaNeeded > 0 ? `+${eloDeltaNeeded} Elo needed` : 'Milestone Achieved!'}
                    </span>
                    <span className="text-[10px] text-slate-400">({nextMilestone.air})</span>
                  </div>
                </div>
              </div>
            </div>

            {/* Milestone Progress Bar */}
            <div className="mb-6">
              <div className="flex justify-between text-xs text-slate-400 mb-1.5 font-mono">
                <span>Current: {currentElo} Elo</span>
                <span>Target: {nextMilestone.elo} Elo ({nextMilestone.rank})</span>
              </div>
              <div className="w-full h-3 rounded-full bg-slate-800 overflow-hidden p-0.5 border border-white/5">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-orange-500 via-amber-400 to-emerald-400 transition-all duration-700 shadow-sm"
                  style={{ width: `${milestoneProgress}%` }}
                />
              </div>
            </div>

            {/* Interactive SVG Chart */}
            <div className="relative bg-[#10141f] rounded-2xl p-4 border border-white/5 overflow-hidden">
              <div className="w-full overflow-x-auto">
                <svg
                  viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                  className="w-full h-48 sm:h-56 select-none"
                >
                  <defs>
                    <linearGradient id="airGrad" x1="0%" y1="0%" x2="0%" y2="100%">
                      <stop offset="0%" stopColor="#f97316" stopOpacity="0.35" />
                      <stop offset="100%" stopColor="#f97316" stopOpacity="0.0" />
                    </linearGradient>
                  </defs>

                  {/* Horizontal Grid lines */}
                  {[0.2, 0.4, 0.6, 0.8].map((ratio, i) => {
                    const y = paddingY + ratio * (svgHeight - 2 * paddingY);
                    return (
                      <line
                        key={i}
                        x1={paddingX}
                        y1={y}
                        x2={svgWidth - paddingX}
                        y2={y}
                        stroke="rgba(255,255,255,0.06)"
                        strokeDasharray="4 4"
                      />
                    );
                  })}

                  {/* Gradient Area */}
                  {areaD && (
                    <path d={areaD} fill="url(#airGrad)" />
                  )}

                  {/* Main Trajectory Line */}
                  {pathD && (
                    <path
                      d={pathD}
                      fill="none"
                      stroke="#f97316"
                      strokeWidth="3.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  )}

                  {/* Data Points */}
                  {coords.map((pt, i) => (
                    <g key={i}>
                      <circle
                        cx={pt.x}
                        cy={pt.y}
                        r="6"
                        className="fill-orange-400 stroke-[#10141f] stroke-2 hover:r-8 cursor-pointer transition-all"
                        onMouseEnter={() => setHoveredPoint(pt)}
                        onClick={() => setHoveredPoint(pt)}
                      />
                      <circle
                        cx={pt.x}
                        cy={pt.y}
                        r="10"
                        className="fill-orange-500/20 opacity-0 hover:opacity-100 transition-opacity pointer-events-none"
                      />
                    </g>
                  ))}
                </svg>
              </div>

              {/* Tooltip for Hovered Node */}
              {hoveredPoint && (
                <div className="mt-3 p-3 rounded-xl bg-[#161a24] border border-orange-500/40 flex items-center justify-between text-xs animate-fadeIn">
                  <div className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-orange-400 animate-ping" />
                    <span className="text-slate-400">Date: <strong className="text-white">{formatIST(hoveredPoint.created_at)}</strong></span>
                  </div>
                  <div>
                    <span className="text-slate-400">Rating: </span>
                    <span className="font-bold font-mono text-orange-400">{Math.round(hoveredPoint.overall_elo)} Elo</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Predicted Rank: </span>
                    <span className="font-bold text-white">{hoveredPoint.predicted_air_bracket}</span>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* =========================================================================
              DATA-DRIVEN DUAL-TRACK NATIONAL RANK PREDICTION DOSSIER (MAIN & ADVANCED)
              ========================================================================= */}
          <div className="bg-[#161a24] border border-orange-500/30 rounded-3xl p-6 sm:p-8 shadow-xl glow-orange-subtle space-y-6">
            {/* Top Bar with Track Switcher */}
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-white/10 pb-5">
              <div>
                <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-orange-500/15 border border-orange-500/30 text-orange-400 text-[10px] font-black uppercase tracking-wider mb-2">
                  <Target className="w-3.5 h-3.5" />
                  <span>Dual-Track Prediction Engine • Pure Mock Test Foundation</span>
                </div>
                <h3 className="text-xl sm:text-2xl font-black text-white tracking-tight flex items-center gap-2 flex-wrap">
                  <span>National Rank Dossier</span>
                  {rankTrack === 'main' ? (
                    mainDossier?.is_calibrated ? (
                      <span className="text-xs font-mono font-bold px-2.5 py-0.5 rounded-full bg-emerald-950 border border-emerald-500/40 text-emerald-400">
                        JEE Main Calibrated ({mainDossier.mocks_count} Mock{mainDossier.mocks_count > 1 ? 's' : ''})
                      </span>
                    ) : (
                      <span className="text-xs font-mono font-bold px-2.5 py-0.5 rounded-full bg-amber-950 border border-amber-500/40 text-amber-400">
                        JEE Main Uncalibrated (0 Mocks)
                      </span>
                    )
                  ) : (
                    advDossier?.is_calibrated ? (
                      <span className={`text-xs font-mono font-bold px-2.5 py-0.5 rounded-full border ${
                        advDossier.is_cutoff_cleared
                          ? 'bg-emerald-950 border-emerald-500/40 text-emerald-400'
                          : 'bg-red-950 border-red-500/40 text-red-400'
                      }`}>
                        {advDossier.crl_status} ({advDossier.mocks_count} Mock{advDossier.mocks_count > 1 ? 's' : ''})
                      </span>
                    ) : (
                      <span className="text-xs font-mono font-bold px-2.5 py-0.5 rounded-full bg-amber-950 border border-amber-500/40 text-amber-400">
                        JEE Advanced Uncalibrated (0 Mocks)
                      </span>
                    )
                  )}
                </h3>
                <p className="text-xs text-slate-400 mt-1 max-w-2xl">
                  {rankTrack === 'main'
                    ? "Piecewise monotonic regression on NTA shift data (14.1L candidates) across Tough, Median, and Easy shifts. Speed duels are excluded; rank is calibrated purely on completed mock tests."
                    : "Historical IIT Common Rank List (CRL) benchmarked against IIT Madras 2024, IIT Guwahati 2023, and IIT Bombay 2022 (~2.5L qualified pool) with strict 10% subject cutoffs in Physics, Chemistry, and Math."
                  }
                </p>
              </div>

              {/* Track Toggle Buttons */}
              <div className="flex items-center gap-2 bg-[#0e111a] p-1.5 rounded-2xl border border-white/10 shrink-0 self-start lg:self-auto">
                <button
                  type="button"
                  onClick={() => {
                    sound.click();
                    setRankTrack('main');
                  }}
                  className={`px-4 py-2 rounded-xl text-xs font-bold font-mono transition flex items-center gap-2 cursor-pointer ${
                    rankTrack === 'main'
                      ? 'bg-orange-500 text-white shadow-lg shadow-orange-950/50'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  <Target className="w-3.5 h-3.5" />
                  <span>JEE Main Track</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    sound.click();
                    setRankTrack('advanced');
                  }}
                  className={`px-4 py-2 rounded-xl text-xs font-bold font-mono transition flex items-center gap-2 cursor-pointer ${
                    rankTrack === 'advanced'
                      ? 'bg-purple-600 text-white shadow-lg shadow-purple-950/50'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  <Zap className="w-3.5 h-3.5" />
                  <span>JEE Advanced Track</span>
                </button>
              </div>
            </div>

            {/* TRACK 1: JEE MAIN DOSSIER */}
            {rankTrack === 'main' && (
              <div className="space-y-6">
                {/* Headline Hero Banner */}
                <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 bg-[#111520] border border-white/10 rounded-2xl p-5">
                  <div>
                    <span className="text-[11px] uppercase font-bold text-slate-400 block mb-0.5">
                      Estimated JEE Main Rank
                    </span>
                    <span className="text-3xl sm:text-4xl font-black font-mono text-orange-400 tracking-tight block">
                      {mainDossier?.is_calibrated ? mainDossier.predicted_air_formatted : 'Requires Full Mock'}
                    </span>
                    <span className="text-xs font-mono text-slate-300 mt-1 block">
                      {mainDossier?.is_calibrated ? mainDossier.predicted_air_range : 'Attempt 1 CBT Full Mock in Mocks Center'}
                    </span>
                  </div>

                  {mainDossier?.is_calibrated && (
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="px-3 py-1 rounded-full text-xs font-mono font-bold bg-emerald-950 border border-emerald-500/40 text-emerald-300">
                        {mainDossier.predicted_percentile}%ile
                      </span>
                      <span className="px-3 py-1 rounded-full text-xs font-mono font-bold bg-cyan-950 border border-cyan-500/40 text-cyan-300">
                        {mainDossier.predicted_jee_main_marks}/300 M
                      </span>
                      <span className="px-3 py-1 rounded-full text-xs font-mono font-bold bg-slate-800 border border-white/10 text-slate-300">
                        {mainDossier.confidence_label}
                      </span>
                    </div>
                  )}
                </div>

                {/* Uncalibrated Callout */}
                {!mainDossier?.is_calibrated && (
                  <div className="bg-gradient-to-r from-amber-950/40 via-[#261f1c] to-[#161a24] border border-amber-500/40 rounded-2xl p-4.5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                    <div className="flex items-start gap-3">
                      <div className="p-2.5 rounded-xl bg-amber-500/20 text-amber-400 border border-amber-500/30 shrink-0 mt-0.5">
                        <AlertTriangle className="w-5 h-5" />
                      </div>
                      <div>
                        <h4 className="text-sm font-bold text-white flex items-center gap-2">
                          <span>Pure Mock Test Calibration Required</span>
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">NTA Standard</span>
                        </h4>
                        <p className="text-xs text-amber-200/80 mt-1 leading-relaxed">
                          JEE Main rank prediction excludes speed duel Elo to prevent rating inflation. It strictly requires at least 1 completed 300-mark CBT Mock Test to calculate your authentic national percentile, tri-shift sensitivity band, and NIT/IIIT cutoff chances.
                        </p>
                      </div>
                    </div>
                    {isOwnProfile && (
                      <button
                        onClick={() => {
                          sound.click();
                          if (onNavigateTab) onNavigateTab('mocks');
                        }}
                        className="px-4 py-2 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-bold font-mono transition shrink-0 cursor-pointer shadow-md shadow-orange-950/50 flex items-center gap-1.5 self-stretch sm:self-auto justify-center"
                      >
                        <span>Take JEE Main Mock</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                )}

                {/* Tri-Metric Cards */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {/* Card 1: NTA Percentile */}
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-4.5 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] uppercase font-bold text-slate-400">NTA Percentile</span>
                        <Sparkles className="w-4 h-4 text-emerald-400" />
                      </div>
                      <div className="text-2xl sm:text-3xl font-black font-mono text-emerald-400">
                        {mainDossier?.is_calibrated ? `${mainDossier.predicted_percentile}%` : '-- %'}
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1 font-mono">
                        {mainDossier?.is_calibrated
                          ? `Top ${(100 - mainDossier.predicted_percentile).toFixed(2)}% Nationwide (14.1L Cohort)`
                          : 'Awaiting 1st JEE Main Mock'}
                      </p>
                    </div>
                    <div className="mt-4 pt-3 border-t border-white/5 text-[10px] text-slate-400">
                      Tier: <strong className="text-slate-200">{p.tier_name || p.air_meta?.tier_name || 'Awaiting Mock'}</strong>
                    </div>
                  </div>

                  {/* Card 2: Projected Marks */}
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-4.5 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] uppercase font-bold text-slate-400">Projected Score</span>
                        <Award className="w-4 h-4 text-cyan-400" />
                      </div>
                      <div className="flex items-baseline gap-1.5">
                        <span className="text-2xl sm:text-3xl font-black font-mono text-cyan-400">
                          {mainDossier?.is_calibrated ? mainDossier.predicted_jee_main_marks : '--'}
                        </span>
                        <span className="text-xs font-bold text-slate-400 font-mono">/ 300</span>
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden mt-2">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-blue-400"
                          style={{ width: `${mainDossier?.is_calibrated ? Math.min(100, Math.round(((mainDossier.predicted_jee_main_marks || 0) / 300) * 100)) : 0}%` }}
                        />
                      </div>
                    </div>
                    <div className="mt-4 pt-3 border-t border-white/5 text-[10px] text-slate-400 flex items-center justify-between">
                      {mainDossier?.is_calibrated ? (
                        <>
                          <span>Weighted Trend: <strong className="text-slate-200">{mainDossier.predicted_jee_main_marks}/300</strong></span>
                          <span className={(mainDossier.predicted_jee_main_marks || 0) >= 92 ? 'text-emerald-400 font-bold' : 'text-amber-400 font-bold'}>
                            {(mainDossier.predicted_jee_main_marks || 0) >= 92 ? 'Cutoff Cleared' : 'Below Cutoff'}
                          </span>
                        </>
                      ) : (
                        <span>Take mock to compute marks</span>
                      )}
                    </div>
                  </div>

                  {/* Card 3: Tri-Shift Sensitivity */}
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-4.5 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] uppercase font-bold text-slate-400">Tri-Shift Sensitivity</span>
                        <Activity className="w-4 h-4 text-orange-400" />
                      </div>
                      {mainDossier?.tri_shift_range ? (
                        <div className="space-y-1.5 text-xs font-mono">
                          <div className="flex justify-between items-center text-emerald-300">
                            <span className="text-[10px] text-slate-400">Tough Shift:</span>
                            <span className="font-bold">{mainDossier.tri_shift_range.tough_shift.air_formatted} ({mainDossier.tri_shift_range.tough_shift.percentile}%ile)</span>
                          </div>
                          <div className="flex justify-between items-center text-amber-300">
                            <span className="text-[10px] text-slate-400">Median Shift:</span>
                            <span className="font-bold">{mainDossier.tri_shift_range.median_shift.air_formatted} ({mainDossier.tri_shift_range.median_shift.percentile}%ile)</span>
                          </div>
                          <div className="flex justify-between items-center text-red-300">
                            <span className="text-[10px] text-slate-400">Easy Shift:</span>
                            <span className="font-bold">{mainDossier.tri_shift_range.easy_shift.air_formatted} ({mainDossier.tri_shift_range.easy_shift.percentile}%ile)</span>
                          </div>
                        </div>
                      ) : (
                        <div className="text-xs text-slate-400 font-mono">Awaiting Full Mock to calculate shift dispersion.</div>
                      )}
                    </div>
                    <div className="mt-4 pt-3 border-t border-white/5 text-[10px] text-slate-400">
                      Normalizes 27 Jan vs 31 Jan score inflation
                    </div>
                  </div>
                </div>

                {/* Dual-Perspective Extrapolation (Partial Syllabus Tests) */}
                {mainDossier?.dual_perspective && !mainDossier.dual_perspective.is_full_syllabus && (
                  <div className="bg-[#111520] border border-cyan-500/20 rounded-2xl p-5">
                    <div className="flex items-center justify-between mb-3">
                      <h4 className="text-xs uppercase font-extrabold tracking-wider text-cyan-400 flex items-center gap-1.5">
                        <Layers className="w-4 h-4" />
                        <span>Dual-Perspective Syllabus Extrapolation</span>
                      </h4>
                      <span className="text-[10px] font-mono text-cyan-300 bg-cyan-950/60 px-2 py-0.5 rounded border border-cyan-500/30">
                        {mainDossier.dual_perspective.scope_desc}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {/* Potential AIR */}
                      <div className="bg-[#171b26] p-4 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-emerald-400 block mb-1">
                          1. Extrapolated Potential AIR
                        </span>
                        <span className="text-lg font-black font-mono text-emerald-300 block">
                          {mainDossier.dual_perspective.extrapolated_potential_formatted}
                        </span>
                        <p className="text-[11px] text-slate-400 mt-1">
                          Projected rank if you maintain your tested accuracy across the full 92-chapter syllabus.
                        </p>
                      </div>
                      {/* Current Floor */}
                      <div className="bg-[#171b26] p-4 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-amber-400 block mb-1">
                          2. Current Preparedness Ceiling (Floor)
                        </span>
                        <span className="text-lg font-black font-mono text-amber-300 block">
                          {mainDossier.dual_perspective.current_preparedness_ceiling_formatted}
                        </span>
                        <p className="text-[11px] text-slate-400 mt-1">
                          Reality check rank if exam happened today, treating all untested chapters as 0 marks.
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                {/* JoSAA NIT/IIIT/DTU Admissibility Matrix */}
                {mainDossier?.admissibility && mainDossier.admissibility.length > 0 && (
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-5">
                    <div className="flex items-center justify-between mb-3.5">
                      <h4 className="text-xs uppercase font-extrabold tracking-wider text-slate-400 flex items-center gap-1.5">
                        <GraduationCap className="w-4 h-4 text-orange-400" />
                        <span>NIT / IIIT / DTU Admission Predictor Matrix (JEE Main)</span>
                      </h4>
                      <span className="text-[10px] text-slate-400 font-mono">JoSAA / CSAB Standards</span>
                    </div>
                    <div className="space-y-2">
                      {mainDossier.admissibility.map((c, idx) => (
                        <div key={idx} className="bg-[#171b26] p-3 rounded-xl border border-white/5 flex items-center justify-between gap-3 text-xs">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="font-bold text-white truncate">{c.college}</span>
                              <span className="text-[9px] font-mono text-slate-400 bg-black/40 px-1.5 py-0.2 rounded border border-white/5">
                                {c.category}
                              </span>
                            </div>
                            <p className="text-[11px] text-slate-400 truncate mt-0.5">
                              {c.branch} • Cutoff ~AIR {c.cutoff_rank.toLocaleString()}
                            </p>
                          </div>
                          <span className={`text-[9px] font-extrabold uppercase px-2.5 py-0.5 rounded border ${
                            c.status === 'Safe' ? 'bg-emerald-950/90 text-emerald-400 border-emerald-500/50' :
                            c.status === 'Target' ? 'bg-amber-950/90 text-amber-300 border-amber-500/50' :
                            c.status === 'Reach' ? 'bg-blue-950/90 text-blue-300 border-blue-500/50' :
                            'bg-slate-800/80 text-slate-400 border-white/10'
                          }`}>
                            {c.status} ({c.chance})
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Strategic Diagnostic Bottlenecks */}
                {mainDossier?.bottlenecks && mainDossier.bottlenecks.length > 0 && (
                  <div className="bg-orange-500/5 border border-orange-500/25 rounded-2xl p-4.5 space-y-2">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-orange-400">
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>JEE Main Strategic Rank Levers:</span>
                    </div>
                    <div className="space-y-1.5 text-[11px] text-slate-300">
                      {mainDossier.bottlenecks.map((b, i) => (
                        <div key={i} className="flex items-start gap-2">
                          <span className="text-orange-400 shrink-0 font-bold">•</span>
                          <span>{b}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Considered Mock Tests Section */}
                {isOwnProfile && mainDossier?.considered_mocks && mainDossier.considered_mocks.length > 0 && (
                  <div className="bg-[#111520] border border-orange-500/25 rounded-2xl p-5 space-y-3.5">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <BookOpen className="w-4 h-4 text-orange-400" />
                        <h4 className="text-xs uppercase font-extrabold tracking-wider text-slate-200">
                          Considered Mock Examinations ({mainDossier.considered_mocks.length})
                        </h4>
                      </div>
                      <span className="text-[10px] text-orange-400 bg-orange-950/80 border border-orange-500/30 px-2 py-0.5 rounded-full font-mono font-bold">
                        AIR Calibration Cohort
                      </span>
                    </div>

                    <p className="text-[11px] text-slate-400 leading-relaxed">
                      Your official All India Rank and NTA percentile models calibrate exclusively on these completed CBT mock tests, applying dynamic recency-decay weighting (50% latest, 30% prior, 20% older).
                    </p>

                    <div className="space-y-2.5">
                      {mainDossier.considered_mocks.map((m, idx) => (
                        <div
                          key={m.code || idx}
                          className="bg-[#161a26] border border-white/5 hover:border-orange-500/40 rounded-xl p-3.5 transition flex flex-col sm:flex-row sm:items-center justify-between gap-3 group"
                        >
                          <div className="space-y-1">
                            <div className="flex items-center gap-2">
                              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-orange-500/15 text-orange-400 border border-orange-500/30">
                                Mock #{idx + 1}
                              </span>
                              <span className="text-[10px] font-mono text-slate-300 font-bold">
                                Room #{m.code}
                              </span>
                              <span className="text-[10px] font-mono text-slate-500">
                                • {formatIST(m.date, { fallback: 'Recent' })}
                              </span>
                            </div>
                            <h5 className="text-xs font-bold text-white group-hover:text-orange-300 transition">
                              {m.preset_name}
                            </h5>
                            <div className="flex flex-wrap items-center gap-3 text-[10px] font-mono text-slate-400">
                              <span>
                                Scope: <strong className="text-slate-200">{m.is_full_syllabus ? 'Full Syllabus' : `~${Math.round((m.coverage_ratio || 0) * 100)}% Syllabus`}</strong>
                              </span>
                              <span>•</span>
                              <span>
                                Accuracy: <strong className={(m.accuracy || 0) >= 70 ? 'text-emerald-400' : 'text-amber-400'}>{m.accuracy || 0}%</strong>
                              </span>
                              <span>•</span>
                              <span>
                                Scaled 300: <strong className="text-orange-400">{m.norm_marks_300}/300 M ({m.norm_pct}%)</strong>
                              </span>
                            </div>
                          </div>

                          <div className="flex items-center gap-3 self-end sm:self-center shrink-0">
                            <div className="text-right font-mono">
                              <span className="text-sm font-black text-white block">
                                {(m.marks || 0) >= 0 ? '+' : ''}{m.marks} / {m.max_marks || 300}
                              </span>
                              <span className="text-[10px] text-slate-400">
                                {m.norm_pct}% score
                              </span>
                            </div>
                            {isOwnProfile && onSelectTest && (
                              <button
                                type="button"
                                onMouseEnter={() => api.rooms.results(m.code).catch(() => {})}
                                onClick={() => {
                                  sound.click();
                                  onSelectTest(m.code, p.username);
                                }}
                                className="px-3 py-1.5 rounded-lg bg-orange-500/15 hover:bg-orange-500 text-orange-400 hover:text-white border border-orange-500/30 font-mono text-[11px] font-bold transition flex items-center gap-1 cursor-pointer"
                              >
                                <span>Analysis</span>
                                <ChevronRight className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* TRACK 2: JEE ADVANCED DOSSIER */}
            {rankTrack === 'advanced' && (
              <div className="space-y-6">
                {/* Headline Hero Banner */}
                <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 bg-[#111520] border border-white/10 rounded-2xl p-5">
                  <div>
                    <span className="text-[11px] uppercase font-bold text-slate-400 block mb-0.5">
                      Estimated IIT Common Rank List (CRL)
                    </span>
                    <span className="text-3xl sm:text-4xl font-black font-mono text-purple-400 tracking-tight block">
                      {advDossier?.is_calibrated ? advDossier.predicted_crl_formatted : 'Requires Advanced Mock'}
                    </span>
                    <span className="text-xs font-mono text-slate-300 mt-1 block">
                      {advDossier?.is_calibrated ? advDossier.predicted_crl_range : 'Attempt 1 JEE Advanced Mock in Mocks Center'}
                    </span>
                  </div>

                  {advDossier?.is_calibrated && (
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className={`px-3 py-1 rounded-full text-xs font-mono font-bold border ${
                        advDossier.is_cutoff_cleared
                          ? 'bg-emerald-950 border-emerald-500/40 text-emerald-300'
                          : 'bg-red-950 border-red-500/40 text-red-300'
                      }`}>
                        {advDossier.crl_status}
                      </span>
                      <span className="px-3 py-1 rounded-full text-xs font-mono font-bold bg-purple-950 border border-purple-500/40 text-purple-300">
                        {advDossier.predicted_percentage}% • {advDossier.predicted_advanced_marks}/360 M
                      </span>
                      <span className="px-3 py-1 rounded-full text-xs font-mono font-bold bg-slate-800 border border-white/10 text-slate-300">
                        {advDossier.confidence_label}
                      </span>
                    </div>
                  )}
                </div>

                {/* Uncalibrated Callout */}
                {!advDossier?.is_calibrated && (
                  <div className="bg-gradient-to-r from-purple-950/40 via-[#211a2e] to-[#161a24] border border-purple-500/40 rounded-2xl p-4.5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                    <div className="flex items-start gap-3">
                      <div className="p-2.5 rounded-xl bg-purple-500/20 text-purple-400 border border-purple-500/30 shrink-0 mt-0.5">
                        <AlertTriangle className="w-5 h-5" />
                      </div>
                      <div>
                        <h4 className="text-sm font-bold text-white flex items-center gap-2">
                          <span>Authentic IIT CRL Calibration Required</span>
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-purple-500/20 text-purple-300 border border-purple-500/30">IIT Standard</span>
                        </h4>
                        <p className="text-xs text-purple-200/80 mt-1 leading-relaxed">
                          JEE Advanced CRL rank cannot be derived simply by scaling JEE Main marks. Getting 50% in JEE Advanced (~180/360) is top ~1,500 CRL, whereas 50% in Main (150/300) is ~35,000 AIR. Complete an official JEE Advanced Mock Test to calibrate your CRL and subject-wise cutoffs.
                        </p>
                      </div>
                    </div>
                    {isOwnProfile && (
                      <button
                        onClick={() => {
                          sound.click();
                          if (onNavigateTab) onNavigateTab('mocks');
                        }}
                        className="px-4 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-bold font-mono transition shrink-0 cursor-pointer shadow-md shadow-purple-950/50 flex items-center gap-1.5 self-stretch sm:self-auto justify-center"
                      >
                        <span>Take Advanced Mock</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                )}

                {/* Tri-Metric Cards */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {/* Card 1: CRL & Qualification */}
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-4.5 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] uppercase font-bold text-slate-400">Common Rank List (CRL)</span>
                        <Sparkles className="w-4 h-4 text-purple-400" />
                      </div>
                      <div className="text-2xl sm:text-3xl font-black font-mono text-purple-400">
                        {advDossier?.is_calibrated && advDossier.is_cutoff_cleared
                          ? `CRL ${advDossier.predicted_crl?.toLocaleString()}`
                          : (advDossier?.crl_status || '--')}
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1 font-mono">
                        {advDossier?.is_calibrated && advDossier.is_cutoff_cleared
                          ? `Top ${((advDossier.predicted_crl / 250000) * 100).toFixed(2)}% of Qualified IIT Aspirants`
                          : 'Awaiting Advanced Mock Qualification'}
                      </p>
                    </div>
                    <div className="mt-4 pt-3 border-t border-white/5 text-[10px] text-slate-400">
                      Cohort: <strong className="text-slate-200">~2.5 Lakh Qualified Candidates</strong>
                    </div>
                  </div>

                  {/* Card 2: Projected 360M Score */}
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-4.5 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] uppercase font-bold text-slate-400">Projected Advanced Score</span>
                        <Award className="w-4 h-4 text-purple-300" />
                      </div>
                      <div className="flex items-baseline gap-1.5">
                        <span className="text-2xl sm:text-3xl font-black font-mono text-purple-300">
                          {advDossier?.is_calibrated ? advDossier.predicted_advanced_marks : '--'}
                        </span>
                        <span className="text-xs font-bold text-slate-400 font-mono">/ 360</span>
                        {advDossier?.is_calibrated && (
                          <span className="text-xs font-mono font-bold text-purple-400 ml-1">
                            ({advDossier.predicted_percentage}%)
                          </span>
                        )}
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden mt-2">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-purple-500 to-indigo-400"
                          style={{ width: `${advDossier?.is_calibrated ? Math.min(100, Math.round(((advDossier.predicted_advanced_marks || 0) / 360) * 100)) : 0}%` }}
                        />
                      </div>
                    </div>
                    <div className="mt-4 pt-3 border-t border-white/5 text-[10px] text-slate-400 flex items-center justify-between">
                      {advDossier?.is_calibrated ? (
                        <>
                          <span>Aggregate Cutoff: <strong className="text-slate-200">23% (~83/360)</strong></span>
                          <span className={(advDossier.predicted_percentage || 0) >= 23 ? 'text-emerald-400 font-bold' : 'text-red-400 font-bold'}>
                            {(advDossier.predicted_percentage || 0) >= 23 ? 'Aggregate Cleared' : 'Below Cutoff'}
                          </span>
                        </>
                      ) : (
                        <span>Take mock to compute marks</span>
                      )}
                    </div>
                  </div>

                  {/* Card 3: Strict 10% Subject Cutoff Compliance */}
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-4.5 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] uppercase font-bold text-slate-400">Subject Cutoffs (Min 10%)</span>
                        <Activity className="w-4 h-4 text-purple-400" />
                      </div>
                      {advDossier?.subject_cutoffs ? (
                        <div className="space-y-1.5 text-xs font-mono">
                          <div className="flex justify-between items-center">
                            <span className="text-[10px] text-slate-400">⚛️ Physics:</span>
                            <span className={`px-1.5 py-0.2 rounded text-[10px] font-bold border ${
                              advDossier.subject_cutoffs.physics?.cleared
                                ? 'bg-emerald-950 text-emerald-300 border-emerald-500/40'
                                : 'bg-red-950 text-red-300 border-red-500/40'
                            }`}>
                              {advDossier.subject_cutoffs.physics?.pct || 0}% {advDossier.subject_cutoffs.physics?.cleared ? '✓' : '✗'}
                            </span>
                          </div>
                          <div className="flex justify-between items-center">
                            <span className="text-[10px] text-slate-400">🧪 Chemistry:</span>
                            <span className={`px-1.5 py-0.2 rounded text-[10px] font-bold border ${
                              advDossier.subject_cutoffs.chemistry?.cleared
                                ? 'bg-emerald-950 text-emerald-300 border-emerald-500/40'
                                : 'bg-red-950 text-red-300 border-red-500/40'
                            }`}>
                              {advDossier.subject_cutoffs.chemistry?.pct || 0}% {advDossier.subject_cutoffs.chemistry?.cleared ? '✓' : '✗'}
                            </span>
                          </div>
                          <div className="flex justify-between items-center">
                            <span className="text-[10px] text-slate-400">📐 Mathematics:</span>
                            <span className={`px-1.5 py-0.2 rounded text-[10px] font-bold border ${
                              advDossier.subject_cutoffs.mathematics?.cleared
                                ? 'bg-emerald-950 text-emerald-300 border-emerald-500/40'
                                : 'bg-red-950 text-red-300 border-red-500/40'
                            }`}>
                              {advDossier.subject_cutoffs.mathematics?.pct || 0}% {advDossier.subject_cutoffs.mathematics?.cleared ? '✓' : '✗'}
                            </span>
                          </div>
                        </div>
                      ) : (
                        <div className="text-xs text-slate-400 font-mono">Awaiting Advanced Mock to check 10% PCM cutoffs.</div>
                      )}
                    </div>
                    <div className="mt-4 pt-3 border-t border-white/5 text-[10px] text-slate-400">
                      Failing any 1 subject locks JoSAA IIT counseling
                    </div>
                  </div>
                </div>

                {/* Historical Year Difficulty Sensitivity (2022 Tough vs 2023 vs 2024 Easy) */}
                {advDossier?.tri_difficulty_range && (
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-5">
                    <h4 className="text-xs uppercase font-extrabold tracking-wider text-slate-400 mb-3 flex items-center gap-1.5">
                      <BarChart2 className="w-3.5 h-3.5 text-purple-400" />
                      <span>Historical IIT CRL Difficulty Shift Sensitivity</span>
                    </h4>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <div className="bg-[#171b26] p-3.5 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-emerald-400 block mb-0.5">Tough Year (e.g. 2022)</span>
                        <span className="text-base font-black font-mono text-white block">
                          {advDossier.tri_difficulty_range.tough_year?.crl_formatted || '--'}
                        </span>
                        <p className="text-[10px] text-slate-400 mt-1">Low cutoff benchmark (55% = Top 500 CRL)</p>
                      </div>
                      <div className="bg-[#171b26] p-3.5 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-purple-400 block mb-0.5">Median Year (e.g. 2023)</span>
                        <span className="text-base font-black font-mono text-white block">
                          {advDossier.tri_difficulty_range.median_year?.crl_formatted || '--'}
                        </span>
                        <p className="text-[10px] text-slate-400 mt-1">Balanced multi-year IIT baseline</p>
                      </div>
                      <div className="bg-[#171b26] p-3.5 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-amber-400 block mb-0.5">High-Scoring Year (e.g. 2024)</span>
                        <span className="text-base font-black font-mono text-white block">
                          {advDossier.tri_difficulty_range.easy_year?.crl_formatted || '--'}
                        </span>
                        <p className="text-[10px] text-slate-400 mt-1">Score-inflated conservative benchmark</p>
                      </div>
                    </div>
                  </div>
                )}

                {/* Dual-Perspective Extrapolation (Partial Syllabus Tests) */}
                {advDossier?.dual_perspective && !advDossier.dual_perspective.is_full_syllabus && (
                  <div className="bg-[#111520] border border-purple-500/20 rounded-2xl p-5">
                    <div className="flex items-center justify-between mb-3">
                      <h4 className="text-xs uppercase font-extrabold tracking-wider text-purple-400 flex items-center gap-1.5">
                        <Layers className="w-4 h-4" />
                        <span>Dual-Perspective Advanced Syllabus Extrapolation</span>
                      </h4>
                      <span className="text-[10px] font-mono text-purple-300 bg-purple-950/60 px-2 py-0.5 rounded border border-purple-500/30">
                        {advDossier.dual_perspective.scope_desc}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {/* Potential CRL */}
                      <div className="bg-[#171b26] p-4 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-emerald-400 block mb-1">
                          1. Extrapolated Potential CRL
                        </span>
                        <span className="text-lg font-black font-mono text-emerald-300 block">
                          {advDossier.dual_perspective.extrapolated_potential_formatted}
                        </span>
                        <p className="text-[11px] text-slate-400 mt-1">
                          Projected CRL if you maintain current mastery across the entire JEE Advanced syllabus.
                        </p>
                      </div>
                      {/* Current Floor */}
                      <div className="bg-[#171b26] p-4 rounded-xl border border-white/5">
                        <span className="text-[10px] uppercase font-bold text-amber-400 block mb-1">
                          2. Current Preparedness Ceiling (Floor)
                        </span>
                        <span className="text-lg font-black font-mono text-amber-300 block">
                          {advDossier.dual_perspective.current_preparedness_ceiling_formatted}
                        </span>
                        <p className="text-[11px] text-slate-400 mt-1">
                          Reality check CRL if Advanced happened today, treating all unattempted chapters as 0 marks.
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                {/* Premier IIT Admissibility Matrix */}
                {advDossier?.admissibility && advDossier.admissibility.length > 0 && (
                  <div className="bg-[#111520] border border-white/10 rounded-2xl p-5">
                    <div className="flex items-center justify-between mb-3.5">
                      <h4 className="text-xs uppercase font-extrabold tracking-wider text-slate-400 flex items-center gap-1.5">
                        <GraduationCap className="w-4 h-4 text-purple-400" />
                        <span>Indian Institute of Technology (IIT) Admissibility Matrix</span>
                      </h4>
                      <span className="text-[10px] text-slate-400 font-mono">JoSAA IIT CRL Standards</span>
                    </div>
                    <div className="space-y-2">
                      {advDossier.admissibility.map((c, idx) => (
                        <div key={idx} className="bg-[#171b26] p-3 rounded-xl border border-white/5 flex items-center justify-between gap-3 text-xs">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="font-bold text-white truncate">{c.college}</span>
                              <span className="text-[9px] font-mono text-slate-400 bg-black/40 px-1.5 py-0.2 rounded border border-white/5">
                                {c.category}
                              </span>
                            </div>
                            <p className="text-[11px] text-slate-400 truncate mt-0.5">
                              {c.branch} • Cutoff ~CRL {c.cutoff_rank.toLocaleString()}
                            </p>
                          </div>
                          <span className={`text-[9px] font-extrabold uppercase px-2.5 py-0.5 rounded border ${
                            c.status === 'Safe' ? 'bg-emerald-950/90 text-emerald-400 border-emerald-500/50' :
                            c.status === 'Target' ? 'bg-amber-950/90 text-amber-300 border-amber-500/50' :
                            c.status === 'Reach' ? 'bg-blue-950/90 text-blue-300 border-blue-500/50' :
                            'bg-slate-800/80 text-slate-400 border-white/10'
                          }`}>
                            {c.status} ({c.chance})
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Strategic Diagnostic Bottlenecks */}
                {advDossier?.bottlenecks && advDossier.bottlenecks.length > 0 && (
                  <div className="bg-purple-500/5 border border-purple-500/25 rounded-2xl p-4.5 space-y-2">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-purple-400">
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>JEE Advanced Strategic Rank Levers:</span>
                    </div>
                    <div className="space-y-1.5 text-[11px] text-slate-300">
                      {advDossier.bottlenecks.map((b, i) => (
                        <div key={i} className="flex items-start gap-2">
                          <span className="text-purple-400 shrink-0 font-bold">•</span>
                          <span>{b}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Considered Advanced Mock Tests Section */}
                {isOwnProfile && advDossier?.considered_mocks && advDossier.considered_mocks.length > 0 && (
                  <div className="bg-[#111520] border border-purple-500/20 rounded-2xl p-5 space-y-3.5">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <BookOpen className="w-4 h-4 text-purple-400" />
                        <h4 className="text-xs uppercase font-extrabold tracking-wider text-slate-200">
                          Considered JEE Advanced Mock Tests ({advDossier.considered_mocks.length})
                        </h4>
                      </div>
                      <span className="text-[10px] text-purple-300 bg-purple-950/80 border border-purple-500/30 px-2 py-0.5 rounded-full font-mono font-bold">
                        CRL Calibration Cohort
                      </span>
                    </div>

                    <p className="text-[11px] text-slate-400 leading-relaxed">
                      Historical Common Rank List (CRL) benchmarked strictly on completed JEE Advanced mock papers. Evaluates aggregate score percentage against IIT qualifying cutoffs and verifies minimum 10% thresholds in Physics, Chemistry, and Math.
                    </p>

                    <div className="space-y-2.5">
                      {advDossier.considered_mocks.map((m, idx) => (
                        <div
                          key={m.code || idx}
                          className="bg-[#161a26] border border-white/5 hover:border-purple-500/40 rounded-xl p-3.5 transition flex flex-col sm:flex-row sm:items-center justify-between gap-3 group"
                        >
                          <div className="space-y-1">
                            <div className="flex items-center gap-2">
                              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-purple-500/15 text-purple-400 border border-purple-500/30">
                                Adv Mock #{idx + 1}
                              </span>
                              <span className="text-[10px] font-mono text-slate-300 font-bold">
                                Room #{m.code}
                              </span>
                              <span className="text-[10px] font-mono text-slate-500">
                                • {formatIST(m.date, { fallback: 'Recent' })}
                              </span>
                            </div>
                            <h5 className="text-xs font-bold text-white group-hover:text-purple-300 transition">
                              {m.preset_name}
                            </h5>
                            <div className="flex flex-wrap items-center gap-3 text-[10px] font-mono text-slate-400">
                              <span>
                                PCM Minimums:{' '}
                                <strong className={m.all_subject_cutoffs_cleared ? 'text-emerald-400' : 'text-rose-400'}>
                                  {m.all_subject_cutoffs_cleared ? 'All Cleared (P,C,M >= 10%)' : `Cutoff Failed in ${m.failing_subjects?.join(', ') || 'Subjects'}`}
                                </strong>
                              </span>
                              <span>•</span>
                              <span>
                                Accuracy: <strong className="text-slate-200">{m.accuracy || 0}%</strong>
                              </span>
                              <span>•</span>
                              <span>
                                Scaled 360: <strong className="text-purple-400">{m.norm_marks_360}/360 M ({m.norm_pct}%)</strong>
                              </span>
                            </div>
                          </div>

                          <div className="flex items-center gap-3 self-end sm:self-center shrink-0">
                            <div className="text-right font-mono">
                              <span className="text-sm font-black text-white block">
                                {(m.marks || 0) >= 0 ? '+' : ''}{m.marks} / {m.max_marks || 360}
                              </span>
                              <span className="text-[10px] text-slate-400">
                                {m.norm_pct}% score
                              </span>
                            </div>
                            {isOwnProfile && onSelectTest && (
                              <button
                                type="button"
                                onMouseEnter={() => api.rooms.results(m.code).catch(() => {})}
                                onClick={() => {
                                  sound.click();
                                  onSelectTest(m.code, p.username);
                                }}
                                className="px-3 py-1.5 rounded-lg bg-purple-500/15 hover:bg-purple-500 text-purple-300 hover:text-white border border-purple-500/30 font-mono text-[11px] font-bold transition flex items-center gap-1 cursor-pointer"
                              >
                                <span>Analysis</span>
                                <ChevronRight className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Subject-Wise Elo Triad */}
          <div className="bg-[#161a24] border border-white/10 rounded-3xl p-6 sm:p-8 shadow-xl">
            <h3 className="text-lg font-bold text-white mb-6 flex items-center gap-2">
              <Flame className="w-5 h-5 text-orange-400" />
              <span>Subject-Wise Elo Strengths</span>
            </h3>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
              {/* Physics */}
              <div className="bg-[#10141f] border border-blue-500/20 rounded-2xl p-5 shadow-md">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs font-bold text-blue-400 uppercase tracking-wider flex items-center gap-1.5">
                    <span>⚛️</span> Physics
                  </span>
                  <span className="text-xl font-black font-mono text-white">{Math.round(p.physics_elo || 1200)}</span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden mb-3">
                  <div
                    className="h-full rounded-full bg-blue-500"
                    style={{ width: `${Math.min(100, Math.round(((p.physics_elo || 1200) / 2000) * 100))}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-slate-400">
                  <span>Target 1500+</span>
                  <span className="font-mono text-blue-400">
                    {Math.round(p.physics_elo) >= 1500 ? 'Master' : `${1500 - Math.round(p.physics_elo)} to Master`}
                  </span>
                </div>
              </div>

              {/* Chemistry */}
              <div className="bg-[#10141f] border border-emerald-500/20 rounded-2xl p-5 shadow-md">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs font-bold text-emerald-400 uppercase tracking-wider flex items-center gap-1.5">
                    <span>🧪</span> Chemistry
                  </span>
                  <span className="text-xl font-black font-mono text-white">{Math.round(p.chemistry_elo || 1200)}</span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden mb-3">
                  <div
                    className="h-full rounded-full bg-emerald-500"
                    style={{ width: `${Math.min(100, Math.round(((p.chemistry_elo || 1200) / 2000) * 100))}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-slate-400">
                  <span>Target 1500+</span>
                  <span className="font-mono text-emerald-400">
                    {Math.round(p.chemistry_elo) >= 1500 ? 'Master' : `${1500 - Math.round(p.chemistry_elo)} to Master`}
                  </span>
                </div>
              </div>

              {/* Mathematics */}
              <div className="bg-[#10141f] border border-amber-500/20 rounded-2xl p-5 shadow-md">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs font-bold text-amber-400 uppercase tracking-wider flex items-center gap-1.5">
                    <span>📐</span> Mathematics
                  </span>
                  <span className="text-xl font-black font-mono text-white">{Math.round(p.math_elo || 1200)}</span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden mb-3">
                  <div
                    className="h-full rounded-full bg-amber-500"
                    style={{ width: `${Math.min(100, Math.round(((p.math_elo || 1200) / 2000) * 100))}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-slate-400">
                  <span>Target 1500+</span>
                  <span className="font-mono text-amber-400">
                    {Math.round(p.math_elo) >= 1500 ? 'Master' : `${1500 - Math.round(p.math_elo)} to Master`}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Two-Factor JEE Readiness & Anti-Farming Matrix Card */}
          <div className="bg-[#161a24] border border-cyan-500/30 rounded-3xl p-6 sm:p-8 shadow-xl relative overflow-hidden">
            <div className="absolute top-0 right-0 w-80 h-80 bg-cyan-500/5 rounded-full blur-3xl pointer-events-none -z-10" />

            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
              <div>
                <h3 className="text-lg font-bold text-white flex items-center gap-2">
                  <Shield className="w-5 h-5 text-cyan-400" />
                  <span>Two-Factor JEE All India Rank (AIR) Readiness Matrix</span>
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  True JEE All India Rank projection evaluates both your problem-solving accuracy (Combat Elo) and your syllabus breadth across all {p.total_syllabus_chapters || 92} chapters.
                </p>
              </div>

              <div className="bg-[#10141f] border border-cyan-500/30 px-3.5 py-1.5 rounded-xl text-xs font-mono text-cyan-300">
                Anti-Farming Shield Active
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-5 mb-6">
              {/* Factor 1: Combat Problem-Solving Skill */}
              <div className="bg-[#10141f] border border-white/10 rounded-2xl p-5">
                <span className="text-[10px] uppercase font-bold text-slate-400 block mb-1">
                  Factor 1: Combat Skill (Elo)
                </span>
                <div className="flex items-baseline gap-2 mb-2">
                  <span className="text-2xl font-black font-mono text-orange-400">
                    {Math.round(p.overall_elo)} Elo
                  </span>
                  <span className="text-xs font-bold text-slate-400">{p.current_division}</span>
                </div>
                <p className="text-xs text-slate-300 leading-relaxed">
                  Reflects your speed and accuracy in questions attempted. Current speed: Top <strong className="text-cyan-400">{p.speed_percentile || 50}%</strong> percentile.
                </p>
              </div>

              {/* Factor 2: Syllabus Breadth */}
              <div className="bg-[#10141f] border border-white/10 rounded-2xl p-5">
                <span className="text-[10px] uppercase font-bold text-slate-400 block mb-1">
                  Factor 2: Syllabus Breadth
                </span>
                <div className="flex items-baseline gap-2 mb-2">
                  <span className="text-2xl font-black font-mono text-cyan-400">
                    {p.syllabus_coverage_percent || 0}%
                  </span>
                  <span className="text-xs font-bold text-slate-400 font-mono">
                    ({p.active_chapters_count || 0}/{p.total_syllabus_chapters || 92} ch)
                  </span>
                </div>
                <p className="text-xs text-slate-300 leading-relaxed">
                  JEE evaluates all {p.total_syllabus_chapters || 92} chapters across Physics, Chemistry, and Math. Mastering a single chapter cannot bypass total syllabus requirements.
                </p>
              </div>

              {/* Factor 3: Next Rank Gate */}
              <div className="bg-[#10141f] border border-white/10 rounded-2xl p-5 flex flex-col justify-between">
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block mb-1">
                    Roadmap Milestone Gate
                  </span>
                  <span className="text-sm font-bold text-white block mb-2 leading-snug">
                    {p.predicted_air_bracket}
                  </span>
                  <p className="text-xs text-amber-300/90 leading-relaxed">
                    {p.air_gate_reason || "Continue expanding your syllabus breadth to unlock higher rank brackets."}
                  </p>
                </div>
              </div>
            </div>

            {/* Anti-Farming Mechanics Notice */}
            <div className="bg-[#10141f]/80 border border-white/5 rounded-2xl p-4 text-xs text-slate-400 flex items-start gap-3">
              <Sparkles className="w-4 h-4 text-orange-400 shrink-0 mt-0.5" />
              <div className="leading-relaxed">
                <strong className="text-slate-200">Anti-Farming & Diminishing Chapter Returns: </strong>
                To guarantee true All India Rank authenticity, practicing the same chapter repeatedly yields diminishing returns on Overall Elo.
                Single-chapter practice primarily builds your <em>Chapter Mastery</em> & <em>Subject Elo</em>, while Multi-Chapter & Full Syllabus battles grant 100% full Overall Elo delta.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* =========================================================================
          TAB 2: SYLLABUS SKILL TREE (SPHERE GRID / PATH OF EXILE CONSTELLATION)
          ========================================================================= */}
      {activeSubTab === 'skills' && (
        <div className="space-y-6 animate-fadeIn">
          <SphereGridSkillTree
            skillTreeData={data.skill_tree?.tree || {}}
            totalMastered={data.skill_tree?.total_mastered || 0}
            totalChapters={data.skill_tree?.total_chapters || p.total_syllabus_chapters || 92}
            masteryPercentage={data.skill_tree?.mastery_percentage || 0}
            onNavigateTab={onNavigateTab}
            onStartPreset={onStartPreset}
            currentUser={currentUser}
            profileUser={p}
            isOwnProfile={isOwnProfile}
          />
        </div>
      )}

      {/* =========================================================================
          TAB 3: TROPHY CASE & ACHIEVEMENTS (PINNABLE BADGES)
          ========================================================================= */}
      {activeSubTab === 'trophies' && (
        <div className="space-y-6 animate-fadeIn">
          {/* Header & Category Filters */}
          <div className="bg-[#161a24] border border-white/10 rounded-3xl p-6 shadow-xl flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <h3 className="text-lg font-bold text-white flex items-center gap-2">
                <Award className="w-5 h-5 text-orange-400" />
                <span>Trophy Cabinet & Milestones</span>
              </h3>
              <p className="text-xs text-slate-400 mt-1">
                Unlock achievements through competitive ladder climbs, chapter masteries, and arena combat streaks.
              </p>
            </div>

            {/* Category Filter Pills */}
            <div className="flex items-center gap-2 overflow-x-auto pb-1 scrollbar-none">
              {['ALL', 'TRIAD', 'ELO', 'SUBJECT', 'COMBAT', 'VOLUME'].map((cat) => (
                <button
                  key={cat}
                  onClick={() => setSelectedAchFilter(cat)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold transition whitespace-nowrap cursor-pointer ${
                    selectedAchFilter === cat
                      ? 'bg-orange-500 text-white shadow-md'
                      : 'bg-[#10141f] text-slate-400 hover:text-white border border-white/10'
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          {/* Achievements Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {(data.achievements || [])
              .filter((ach) => selectedAchFilter === 'ALL' || ach.category === selectedAchFilter)
              .map((ach) => {
                const isPinned = pinnedIds.includes(ach.id);
                return (
                  <div
                    key={ach.id}
                    className={`rounded-2xl p-5 border transition-all flex flex-col justify-between ${
                      ach.is_unlocked
                        ? 'bg-[#161a24] border-amber-500/30 shadow-[0_0_20px_rgba(245,158,11,0.06)]'
                        : 'bg-[#12151f] border-white/5 opacity-70'
                    }`}
                  >
                    <div>
                      <div className="flex items-start justify-between gap-3 mb-3">
                        <div className="w-12 h-12 rounded-2xl bg-[#10141f] border border-white/10 flex items-center justify-center text-2xl shadow-inner shrink-0">
                          {ach.icon}
                        </div>
                        <div className="flex flex-col items-end gap-1">
                          <span className={`text-[9px] font-black uppercase px-2 py-0.5 rounded-full border ${
                            ach.is_unlocked
                              ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                              : 'bg-slate-800 text-slate-400 border-slate-700'
                          }`}>
                            {ach.is_unlocked ? 'Unlocked' : 'In Progress'}
                          </span>

                          {/* Pin / Unpin Button for Profile Owner */}
                          {isOwnProfile && ach.is_unlocked && (
                            <button
                              onClick={() => handleTogglePinBadge(ach.id)}
                              className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-lg border transition cursor-pointer ${
                                isPinned
                                  ? 'bg-amber-500 text-black border-amber-400'
                                  : 'bg-white/5 hover:bg-white/10 text-slate-300 border-white/15'
                              }`}
                              title={isPinned ? 'Unpin from passport banner' : 'Pin to passport banner'}
                            >
                              {isPinned ? <PinOff className="w-2.5 h-2.5" /> : <Pin className="w-2.5 h-2.5" />}
                              <span>{isPinned ? 'Pinned' : 'Pin'}</span>
                            </button>
                          )}
                        </div>
                      </div>

                      <h4 className="text-sm font-bold text-white mb-1">{ach.title}</h4>
                      <p className="text-xs text-slate-400 mb-4">{ach.description}</p>
                    </div>

                    {/* Progress Bar */}
                    <div>
                      <div className="flex justify-between text-[11px] font-mono text-slate-400 mb-1">
                        <span>{ach.current} / {ach.target}</span>
                        <span className={ach.is_unlocked ? 'text-amber-400 font-bold' : 'text-slate-400'}>
                          {ach.progress_percent}%
                        </span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all duration-500 ${
                            ach.is_unlocked
                              ? 'bg-gradient-to-r from-amber-400 to-yellow-500'
                              : 'bg-slate-600'
                          }`}
                          style={{ width: `${Math.min(100, ach.progress_percent)}%` }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
          </div>
        </div>
      )}

      {/* =========================================================================
          TAB 4: MOCK EXAMINATION PAPERS & TEST ARCHIVES (SCORECARDS)
          ========================================================================= */}
      {activeSubTab === 'tests' && (
        !isOwnProfile ? (
          <div className="bg-[#161a24] border border-white/10 rounded-3xl p-8 sm:p-12 text-center max-w-lg mx-auto my-8 animate-fadeIn">
            <div className="w-16 h-16 rounded-2xl bg-amber-500/10 border border-amber-500/30 flex items-center justify-center mx-auto mb-4 text-amber-400 shadow-lg shadow-amber-950/20">
              <Shield className="w-8 h-8" />
            </div>
            <h3 className="text-lg font-bold text-white mb-2">Test History is Confidential</h3>
            <p className="text-slate-400 text-sm leading-relaxed mb-5">
              Candidate examination scorecards, test analytics, and question derivations are private to <strong className="text-slate-200">@{p.username}</strong>.
            </p>
            <div className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#11141d] border border-white/10 text-xs font-mono text-slate-300">
              <span>🔒 Candidate Privacy Shield Enforced</span>
            </div>
          </div>
        ) : (
        <div className="space-y-6 animate-fadeIn">
          {/* Header Banner */}
          <div className="bg-[#161a24] border border-white/10 rounded-3xl p-6 shadow-xl flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <h3 className="text-lg font-bold text-white flex items-center gap-2">
                <FileText className="w-5 h-5 text-orange-400" />
                <span>{isOwnProfile ? 'Your Completed Mock Examination Papers' : `${p.username}'s Mock Papers & Test History`}</span>
              </h3>
              <p className="text-xs text-slate-400 mt-1">
                Full chronological archive of timed JEE NTA papers, custom blueprint tests, and diagnostic scorecards.
              </p>
            </div>

            {/* Quick Metrics */}
            <div className="flex items-center gap-3">
              <div className="bg-[#11141d] border border-white/10 px-4 py-2.5 rounded-2xl text-center">
                <span className="text-[10px] font-mono uppercase text-slate-400 block">Total Papers</span>
                <span className="text-base font-black font-mono text-orange-400">{(data.test_history || []).filter((t) => t.status !== 'DELETED').length}</span>
              </div>
              <div className="bg-[#11141d] border border-white/10 px-4 py-2.5 rounded-2xl text-center">
                <span className="text-[10px] font-mono uppercase text-slate-400 block">Avg Accuracy</span>
                <span className="text-base font-black font-mono text-emerald-400">
                  {(() => {
                    const activeTests = (data.test_history || []).filter((t) => t.status !== 'DELETED');
                    return activeTests.length > 0
                      ? Math.round(activeTests.reduce((acc, t) => acc + (t.accuracy || 0), 0) / activeTests.length)
                      : 0;
                  })()}%
                </span>
              </div>
            </div>
          </div>

          {/* Tests List */}
          {(data.test_history || []).filter((t) => t.status !== 'DELETED').length > 0 ? (
            <div className="space-y-3.5">
              {(data.test_history || []).filter((t) => t.status !== 'DELETED').map((t, idx) => {
                const marksPct = t.marks_percentage || 0;
                const scoreColor = marksPct >= 60 ? 'text-emerald-400' : marksPct >= 35 ? 'text-amber-400' : 'text-orange-400';
                const formattedDate = formatIST(t.finished_at || t.completed_at || t.created_at);

                return (
                  <div
                    key={t.room_id || t.code || idx}
                    className="bg-[#161a24] border border-white/10 rounded-2xl p-5 hover:border-white/20 transition-all shadow-md flex flex-col md:flex-row items-stretch md:items-center justify-between gap-5"
                  >
                    {/* Left: Test Details & Badges */}
                    <div className="space-y-1.5 flex-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[10px] font-mono font-bold px-2.5 py-0.5 rounded-lg bg-orange-500/15 text-orange-400 border border-orange-500/30">
                          {t.target_exam === 'MAIN' ? 'JEE Main (NTA)' : t.target_exam === 'ADVANCED' ? 'JEE Advanced' : t.target_exam || 'JEE Main'}
                        </span>
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded-lg bg-white/5 text-slate-300 border border-white/10">
                          {t.mode === 'MOCK_TEST' ? 'Full Mock Exam' : 'Custom Blueprint'}
                        </span>
                        <span className="text-[10px] font-mono text-slate-500 flex items-center gap-1">
                          <Calendar className="w-3 h-3" />
                          <span>{formattedDate}</span>
                        </span>
                      </div>

                      <h4 className="text-sm sm:text-base font-bold text-white truncate">
                        {t.preset_name || `Test Paper #${t.code}`}
                      </h4>

                      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400 font-mono">
                        <span>{t.total_questions} Questions</span>
                        <span>•</span>
                        <span>{t.duration_minutes || 180} Mins</span>
                        <span>•</span>
                        <span className="text-emerald-400 font-bold">{t.correct_count} Correct</span>
                        <span className="text-red-400 font-bold">{t.incorrect_count} Incorrect</span>
                        <span className="text-slate-400">{t.unattempted_count} Skipped</span>
                      </div>
                    </div>

                    {/* Middle: Marks & Accuracy Metrics */}
                    <div className="flex items-center gap-5 border-t md:border-t-0 md:border-l border-white/10 pt-3 md:pt-0 md:pl-5 shrink-0">
                      <div className="text-center md:text-right">
                        <span className="text-[10px] font-mono uppercase text-slate-400 block">Marks Scored</span>
                        <span className={`text-lg font-black font-mono ${scoreColor}`}>
                          {t.marks} <span className="text-xs text-slate-500">/ {t.max_marks}</span>
                        </span>
                        <span className="text-[10px] text-slate-400 font-mono block">
                          ({marksPct}%{t.max_marks && t.max_marks !== 300 ? ` • ${t.scaled_marks_300 !== undefined ? t.scaled_marks_300 : Math.round((t.marks / t.max_marks) * 300)}/300` : ''})
                        </span>
                      </div>

                      <div className="text-center md:text-right">
                        <span className="text-[10px] font-mono uppercase text-slate-400 block">Accuracy</span>
                        <span className="text-lg font-black font-mono text-white">
                          {t.accuracy}%
                        </span>
                        <span className="text-[10px] text-slate-400 font-mono block">
                          {t.total_attempted} attempted
                        </span>
                      </div>
                    </div>

                    {/* Right: Review Paper CTA */}
                    <div className="shrink-0 flex items-center justify-end">
                      <button
                        onClick={() => {
                          if (onSelectTest) {
                            onSelectTest(t.code, p.username);
                          } else if (onNavigateTab) {
                            onNavigateTab('history');
                          }
                        }}
                        className="w-full md:w-auto px-4 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-bold text-xs shadow-md shadow-orange-500/20 transition cursor-pointer flex items-center justify-center gap-1.5"
                      >
                        <span>Review Paper & Analysis</span>
                        <ChevronRight className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="bg-[#161a24] border border-white/10 rounded-3xl p-12 text-center">
              <FileText className="w-12 h-12 text-slate-400 mx-auto mb-3" />
              <h4 className="text-base font-bold text-white mb-1">
                {isOwnProfile ? 'No Mock Examination Papers Recorded Yet' : `No Completed Tests Found for @${p.username}`}
              </h4>
              <p className="text-xs text-slate-400 max-w-sm mx-auto mb-5">
                {isOwnProfile
                  ? 'Attempt an official NTA Mock Test or create a custom Blueprint paper to start building your test history.'
                  : `${p.username} has not completed any full mock examination papers yet.`}
              </p>
              {isOwnProfile && (
                <button
                  onClick={() => {
                    if (onNavigateTab) onNavigateTab('mocks');
                  }}
                  className="px-5 py-2.5 rounded-2xl bg-orange-500 hover:bg-orange-600 text-white font-bold text-xs shadow-lg shadow-orange-500/20 transition cursor-pointer"
                >
                  Enter Mock Examination Center
                </button>
              )}
            </div>
          )}
        </div>
        )
      )}

      {/* =========================================================================
          TAB 5: BATTLE LOG & MATCH HISTORY (CHESS.COM STYLE)
          ========================================================================= */}
      {activeSubTab === 'matches' && (
        <div className="space-y-4 animate-fadeIn">
          <div className="bg-[#161a24] border border-white/10 rounded-3xl p-6 shadow-xl mb-6">
            <h3 className="text-lg font-bold text-white flex items-center gap-2">
              <Swords className="w-5 h-5 text-orange-400" />
              <span>Competitive Duel History & Battle Log</span>
            </h3>
            <p className="text-xs text-slate-400 mt-1">
              Live record of recent 1v1 Speed Duels and Arena showdowns.
            </p>
          </div>

          {(data.match_history || []).length > 0 ? (
            <div className="space-y-3">
              {data.match_history.map((m, idx) => {
                const isWin = m.result === 'WIN';
                const isLoss = m.result === 'LOSS';
                const pillClass = isWin
                  ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40'
                  : isLoss
                  ? 'bg-red-500/20 text-red-400 border-red-500/40'
                  : 'bg-amber-500/20 text-amber-400 border-amber-500/40';

                return (
                  <div
                    key={idx}
                    className="bg-[#161a24] border border-white/10 rounded-2xl p-4 sm:p-5 flex flex-col sm:flex-row items-center justify-between gap-4 hover:border-white/20 transition-all shadow-md"
                  >
                    {/* Left: Result Pill & Date */}
                    <div className="flex items-center gap-3 w-full sm:w-auto">
                      <span className={`text-xs font-black uppercase px-3 py-1 rounded-xl border font-mono ${pillClass}`}>
                        {m.result}
                      </span>
                      <div className="font-mono text-xs">
                        <span className={`font-black ${isWin ? 'text-emerald-400' : isLoss ? 'text-red-400' : 'text-amber-400'}`}>
                          {m.elo_delta} Elo
                        </span>
                        <span className="text-slate-400 block text-[10px]">{formatIST(m.date || m.created_at)}</span>
                      </div>
                    </div>

                    {/* Middle: Opponent Card & Score Showdown */}
                    <div className="flex items-center justify-center gap-4 flex-1 w-full sm:w-auto">
                      <div className="text-center sm:text-right">
                        <span className="text-[10px] uppercase font-bold text-slate-400 block">
                          {isOwnProfile ? 'Your Score' : `${p.username}'s Score`}
                        </span>
                        <span className="text-base font-black font-mono text-white">{m.my_score} pts</span>
                      </div>

                      <span className="text-xs font-black text-slate-400">VS</span>

                      {/* Opponent Identity */}
                      <button
                        type="button"
                        onClick={() => {
                          if (m.opponent?.username && onViewProfile && m.opponent?.username !== 'Practice Arena Bot') {
                            onViewProfile(m.opponent.username);
                          }
                        }}
                        className="flex items-center gap-2.5 text-left hover:opacity-80 transition cursor-pointer group"
                      >
                        <div className="w-9 h-9 rounded-xl bg-[#10141f] border border-white/15 flex items-center justify-center text-lg shrink-0 group-hover:border-orange-500/50">
                          {AVATAR_MAP[m.opponent?.avatar_id] || '🤖'}
                        </div>
                        <div className="text-left">
                          <span className="text-xs font-bold text-white block truncate max-w-[140px] group-hover:text-orange-400">
                            {m.opponent?.username || 'Opponent'}
                          </span>
                          <span className="text-[10px] text-slate-400 font-mono block">
                            {Math.round(m.opponent?.elo || 1200)} Elo • {m.opponent?.score || 0} pts
                          </span>
                        </div>
                      </button>
                    </div>

                    {/* Right: Target Exam Badge & Quick Action */}
                    <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
                      <span className="text-[10px] font-bold px-2.5 py-1 rounded-lg bg-black/40 border border-white/10 text-slate-300">
                        {m.target_exam}
                      </span>
                      <button
                        onClick={() => {
                          if (onNavigateTab) onNavigateTab('arena');
                        }}
                        className="text-xs font-bold px-3 py-1.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white transition cursor-pointer shadow-md shadow-orange-500/20"
                      >
                        Play Arena
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="bg-[#161a24] border border-white/10 rounded-3xl p-12 text-center">
              <Swords className="w-12 h-12 text-slate-400 mx-auto mb-3" />
              <h4 className="text-base font-bold text-white mb-1">No Arena Matches Recorded Yet</h4>
              <p className="text-xs text-slate-400 max-w-sm mx-auto mb-5">
                Join or host a 1v1 Speed Duel or Knockout Tournament to begin building your competitive battle log.
              </p>
              <button
                onClick={() => {
                  if (onNavigateTab) onNavigateTab('arena');
                }}
                className="px-5 py-2.5 rounded-2xl bg-orange-500 hover:bg-orange-600 text-white font-bold text-xs shadow-lg shadow-orange-500/20 transition cursor-pointer"
              >
                Enter Arena
              </button>
            </div>
          )}
        </div>
      )}

      {/* =========================================================================
          EDIT PASSPORT CUSTOMIZATION MODAL (IDENTITY SUITE)
          ========================================================================= */}
      {editModalOpen && typeof document !== 'undefined' && createPortal(
        <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-fadeIn">
          <div className="bg-[#141724] border border-white/15 rounded-3xl p-6 sm:p-8 max-w-lg w-full max-h-[90vh] overflow-y-auto shadow-2xl relative">
            <h3 className="text-xl font-black text-white mb-1 flex items-center gap-2">
              <Edit3 className="w-5 h-5 text-orange-400" />
              <span>Customize Aspirant Passport</span>
            </h3>
            <p className="text-xs text-slate-400 mb-6">
              Personalize your dream target college, examination date, banner aesthetics, and avatar.
            </p>

            <form onSubmit={handleSaveProfile} className="space-y-5">
              {/* Target College */}
              <div>
                <label className="text-xs font-bold text-slate-300 block mb-1.5 flex items-center gap-1.5">
                  <GraduationCap className="w-3.5 h-3.5 text-orange-400" />
                  <span>Target Dream College</span>
                </label>
                <input
                  type="text"
                  value={editForm.target_college}
                  onChange={(e) => setEditForm({ ...editForm, target_college: e.target.value })}
                  placeholder="e.g. IIT Bombay (Computer Science)"
                  className="w-full bg-[#1c2130] border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-white focus:outline-none focus:border-orange-500 transition mb-2"
                  maxLength={60}
                />
                <div className="flex flex-wrap gap-1.5">
                  {COLLEGE_PRESETS.slice(0, 4).map((col) => (
                    <button
                      key={col}
                      type="button"
                      onClick={() => setEditForm({ ...editForm, target_college: col })}
                      className="text-[10px] px-2 py-0.5 rounded-lg bg-white/5 hover:bg-white/15 text-slate-300 border border-white/10 transition cursor-pointer"
                    >
                      {col.split('(')[0].trim()}
                    </button>
                  ))}
                </div>
              </div>

              {/* Target Exam Date */}
              <div>
                <label className="text-xs font-bold text-slate-300 block mb-1.5 flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-cyan-400" />
                  <span>Target Exam Milestone</span>
                </label>
                <input
                  type="text"
                  value={editForm.target_exam_date}
                  onChange={(e) => setEditForm({ ...editForm, target_exam_date: e.target.value })}
                  placeholder="e.g. JEE Main Jan 2026"
                  className="w-full bg-[#1c2130] border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-white focus:outline-none focus:border-orange-500 transition mb-2"
                  maxLength={40}
                />
                <div className="flex flex-wrap gap-1.5">
                  {EXAM_PRESETS.map((ex) => (
                    <button
                      key={ex}
                      type="button"
                      onClick={() => setEditForm({ ...editForm, target_exam_date: ex })}
                      className="text-[10px] px-2 py-0.5 rounded-lg bg-white/5 hover:bg-white/15 text-slate-300 border border-white/10 transition cursor-pointer"
                    >
                      {ex}
                    </button>
                  ))}
                </div>
              </div>

              {/* Bio / Aspirant Motto */}
              <div>
                <label className="text-xs font-bold text-slate-300 block mb-1.5">
                  Aspirant Motto / Bio (Max 120 chars)
                </label>
                <textarea
                  value={editForm.bio}
                  onChange={(e) => setEditForm({ ...editForm, bio: e.target.value })}
                  rows={2}
                  maxLength={120}
                  className="w-full bg-[#1c2130] border border-white/10 rounded-xl px-3.5 py-2 text-xs text-white focus:outline-none focus:border-orange-500 transition resize-none"
                  placeholder="Your personal drive or motto..."
                />
              </div>

              {/* Custom Banner Header & Theme Selector */}
              <div>
                <label className="text-xs font-bold text-slate-300 block mb-1.5 flex items-center justify-between">
                  <span>Passport Banner Header</span>
                  {editForm.banner_image_url && (
                    <span className="text-[10px] text-emerald-400 font-mono font-bold">Custom Photo Active</span>
                  )}
                </label>

                {/* Banner Media Actions & Live Preview */}
                <div className="mb-3 p-3 rounded-2xl bg-[#1c2130] border border-white/10">
                  {editForm.banner_image_url ? (
                    <div className="space-y-2.5">
                      <div className="relative h-20 rounded-xl overflow-hidden border border-white/20">
                        <img src={editForm.banner_image_url} alt="Banner Preview" className="w-full h-full object-cover" />
                        <div className="absolute inset-0 bg-gradient-to-r from-black/80 via-black/50 to-black/80 flex items-center px-3">
                          <span className="text-xs font-bold text-white truncate">{p.username}</span>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <label className="flex-1 py-1.5 px-3 rounded-xl bg-white/10 hover:bg-white/20 text-slate-200 text-xs font-bold transition cursor-pointer flex items-center justify-center gap-1.5">
                          <Upload className="w-3.5 h-3.5 text-orange-400" />
                          <span>Change Photo</span>
                          <input type="file" accept="image/*" onChange={(e) => handleFileSelect(e, 'banner')} className="hidden" />
                        </label>
                        <button
                          type="button"
                          onClick={() => setEditForm({ ...editForm, banner_image_url: null })}
                          className="py-1.5 px-3 rounded-xl bg-red-500/15 hover:bg-red-500/25 text-red-300 text-xs font-bold transition cursor-pointer flex items-center gap-1 border border-red-500/30"
                          title="Remove custom banner and use theme preset"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>Remove</span>
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      <div className={`relative h-20 rounded-xl overflow-hidden border border-white/20 ${
                        BANNER_THEMES[editForm.banner_theme]?.bannerClasses || BANNER_THEMES.orange_cyber.bannerClasses
                      }`}>
                        <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-transparent to-transparent flex items-end px-3 py-1.5">
                          <span className="text-xs font-bold text-white truncate">{p.username} (Theme Preset Active)</span>
                        </div>
                      </div>
                      <div className="flex items-center justify-between gap-3 pt-0.5">
                        <div className="text-left">
                          <span className="text-xs text-slate-200 font-bold block">Upload Panoramic Banner</span>
                          <span className="text-[10px] text-slate-400">Panoramic ratio (3.75:1) • Compressed to WebP</span>
                        </div>
                        <label className="py-2 px-3 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-bold transition cursor-pointer flex items-center gap-1.5 shadow-md shadow-orange-500/20 shrink-0">
                          <Upload className="w-3.5 h-3.5" />
                          <span>Upload Banner</span>
                          <input type="file" accept="image/*" onChange={(e) => handleFileSelect(e, 'banner')} className="hidden" />
                        </label>
                      </div>
                    </div>
                  )}
                </div>

                <span className="text-[11px] font-semibold text-slate-400 block mb-1.5">Theme Gradient Fallback:</span>
                <div className="grid grid-cols-2 gap-2">
                  {Object.values(BANNER_THEMES).map((th) => (
                    <button
                      key={th.id}
                      type="button"
                      onClick={() => setEditForm({ ...editForm, banner_theme: th.id })}
                      className={`p-2 rounded-xl border flex items-center gap-2 transition cursor-pointer text-left ${
                        editForm.banner_theme === th.id
                          ? 'border-white bg-white/10 shadow-md'
                          : 'border-white/10 bg-[#1c2130] hover:bg-white/5'
                      }`}
                    >
                      <span className={`w-3.5 h-3.5 rounded-full bg-gradient-to-br ${th.swatch} shrink-0`} />
                      <span className="text-xs font-bold text-white truncate">{th.label}</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Custom Avatar & Emoji Crest Selector */}
              <div>
                <label className="text-xs font-bold text-slate-300 block mb-1.5 flex items-center justify-between">
                  <span>Aspirant Avatar</span>
                  {editForm.avatar_image_url && (
                    <span className="text-[10px] text-emerald-400 font-mono font-bold">Custom Photo Active</span>
                  )}
                </label>

                {/* Avatar Media Actions & Live Preview */}
                <div className="mb-3 p-3 rounded-2xl bg-[#1c2130] border border-white/10 flex items-center gap-4">
                  <div className={`w-14 h-14 rounded-2xl overflow-hidden bg-[#121622] flex items-center justify-center shrink-0 border border-white/15 ${ringStyle}`}>
                    {editForm.avatar_image_url ? (
                      <img src={editForm.avatar_image_url} alt="Avatar Preview" className="w-full h-full object-cover" />
                    ) : (
                      <span className="text-2xl">{AVATAR_MAP[editForm.avatar_id] || '🔥'}</span>
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <label className="py-1.5 px-3 rounded-xl bg-white/10 hover:bg-white/20 text-slate-200 text-xs font-bold transition cursor-pointer flex items-center gap-1.5">
                        <Upload className="w-3.5 h-3.5 text-orange-400" />
                        <span>{editForm.avatar_image_url ? 'Change Photo' : 'Upload Custom Photo'}</span>
                        <input type="file" accept="image/*" onChange={(e) => handleFileSelect(e, 'avatar')} className="hidden" />
                      </label>
                      {editForm.avatar_image_url && (
                        <button
                          type="button"
                          onClick={() => setEditForm({ ...editForm, avatar_image_url: null })}
                          className="py-1.5 px-2.5 rounded-xl bg-red-500/15 hover:bg-red-500/25 text-red-300 text-xs font-bold transition cursor-pointer flex items-center gap-1 border border-red-500/30"
                          title="Revert to emoji crest"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>Remove</span>
                        </button>
                      )}
                    </div>
                    <span className="text-[10px] text-slate-400 block mt-1">Square crop • Compressed to WebP (&lt;30KB)</span>
                  </div>
                </div>

                <span className="text-[11px] font-semibold text-slate-400 block mb-1.5">Emoji Crest Fallback:</span>
                <div className="grid grid-cols-5 gap-2">
                  {Object.entries(AVATAR_MAP).map(([avKey, avIcon]) => (
                    <button
                      key={avKey}
                      type="button"
                      onClick={() => setEditForm({ ...editForm, avatar_id: avKey })}
                      className={`h-10 rounded-xl flex items-center justify-center text-lg transition cursor-pointer border ${
                        editForm.avatar_id === avKey
                          ? 'bg-orange-500/20 border-orange-500 ring-2 ring-orange-500/50'
                          : 'bg-[#1c2130] border-white/10 hover:bg-white/5'
                      }`}
                    >
                      {avIcon}
                    </button>
                  ))}
                </div>
              </div>

              {/* Title Selector */}
              <div>
                <label className="text-xs font-bold text-slate-300 block mb-1.5">
                  Honorary Title
                </label>
                <select
                  value={editForm.title}
                  onChange={(e) => setEditForm({ ...editForm, title: e.target.value })}
                  className="w-full bg-[#1c2130] border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-white focus:outline-none focus:border-orange-500 transition"
                >
                  {TITLE_PRESETS.map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
              </div>

              {/* Action Buttons */}
              <div className="flex items-center gap-3 pt-3 border-t border-white/10">
                <button
                  type="button"
                  onClick={() => setEditModalOpen(false)}
                  className="flex-1 py-2.5 rounded-xl bg-white/5 hover:bg-white/10 text-slate-300 text-xs font-bold transition cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="flex-1 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-bold transition cursor-pointer shadow-lg shadow-orange-500/20 disabled:opacity-50 flex items-center justify-center gap-1.5"
                >
                  {saving && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
                  <span>Save Passport Changes</span>
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {/* =========================================================================
          SECONDARY MEDIA CROP / ZOOM / PAN MODAL
          ========================================================================= */}
      {cropState.isOpen && typeof document !== 'undefined' && createPortal(
        <div className="fixed inset-0 z-[10000] flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-fadeIn">
          <div className="bg-[#121622] border border-orange-500/40 rounded-3xl p-6 sm:p-7 max-w-lg w-full shadow-2xl relative text-center">
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-white/10">
              <div className="text-left">
                <h4 className="text-base font-black text-white flex items-center gap-2">
                  <ImageIcon className="w-4 h-4 text-orange-400" />
                  <span>{cropState.type === 'avatar' ? 'Adjust Aspirant Avatar' : 'Adjust Panoramic Banner'}</span>
                </h4>
                <p className="text-[11px] text-slate-400">
                  {cropState.type === 'avatar' ? 'Center & scale your profile photo (256x256 WebP).' : 'Frame your panoramic passport banner (1200x320 WebP).'}
                </p>
              </div>
              {cropPreview?.sizeKb && (
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 font-bold shrink-0">
                  ~{cropPreview.sizeKb} KB
                </span>
              )}
            </div>

            {/* Live Crop Preview Window */}
            <div className="mb-5 flex justify-center items-center py-3 bg-[#0b0e17] rounded-2xl border border-white/5 overflow-hidden">
              {cropState.type === 'avatar' ? (
                <div className="relative p-2">
                  <div className={`w-32 h-32 rounded-3xl overflow-hidden bg-[#181d2c] flex items-center justify-center shadow-2xl ${ringStyle}`}>
                    {cropPreview?.dataUrl ? (
                      <img src={cropPreview.dataUrl} alt="Preview" className="w-full h-full object-cover rounded-3xl" />
                    ) : (
                      <RefreshCw className="w-6 h-6 animate-spin text-orange-400" />
                    )}
                  </div>
                  <div className={`absolute -bottom-1 left-1/2 -translate-x-1/2 text-[8px] font-black uppercase px-2 py-0.5 rounded-full border shadow ${divStyle}`}>
                    {p.current_division}
                  </div>
                </div>
              ) : (
                <div className="relative w-full max-w-md h-28 rounded-xl overflow-hidden border border-white/15 shadow-xl bg-[#141724]">
                  {cropPreview?.dataUrl ? (
                    <img src={cropPreview.dataUrl} alt="Preview" className="w-full h-full object-cover" />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-slate-500 text-xs">Loading...</div>
                  )}
                  <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-transparent pointer-events-none flex items-end p-2.5">
                    <div className="text-left">
                      <span className="text-xs font-black text-white">{p.username}</span>
                      <span className="block text-[9px] text-slate-300 font-mono">{editForm.title || 'JEE Aspirant'}</span>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Interactive Zoom & Pan Controls */}
            <div className="space-y-3.5 mb-6 text-left bg-[#171c2b] p-3.5 rounded-2xl border border-white/5">
              {/* Zoom Slider */}
              <div>
                <div className="flex items-center justify-between text-xs font-bold text-slate-300 mb-1">
                  <span className="flex items-center gap-1.5"><ZoomIn className="w-3.5 h-3.5 text-orange-400" /> Zoom Scale</span>
                  <span className="font-mono text-orange-400">{cropState.zoom.toFixed(2)}x</span>
                </div>
                <input
                  type="range"
                  min="1"
                  max="3"
                  step="0.05"
                  value={cropState.zoom}
                  onChange={(e) => setCropState({ ...cropState, zoom: parseFloat(e.target.value) })}
                  className="w-full accent-orange-500 cursor-pointer h-1.5 bg-slate-700 rounded-lg"
                />
              </div>

              {/* Horizontal Pan Slider */}
              <div>
                <div className="flex items-center justify-between text-xs font-bold text-slate-300 mb-1">
                  <span className="flex items-center gap-1.5"><Move className="w-3.5 h-3.5 text-cyan-400" /> Horizontal Shift</span>
                  <span className="font-mono text-cyan-400">{cropState.panX > 0 ? `+${cropState.panX}` : cropState.panX}%</span>
                </div>
                <input
                  type="range"
                  min="-50"
                  max="50"
                  step="1"
                  value={cropState.panX}
                  onChange={(e) => setCropState({ ...cropState, panX: parseInt(e.target.value, 10) })}
                  className="w-full accent-cyan-500 cursor-pointer h-1.5 bg-slate-700 rounded-lg"
                />
              </div>

              {/* Vertical Pan Slider */}
              <div>
                <div className="flex items-center justify-between text-xs font-bold text-slate-300 mb-1">
                  <span className="flex items-center gap-1.5"><Move className="w-3.5 h-3.5 text-purple-400 rotate-90" /> Vertical Shift</span>
                  <span className="font-mono text-purple-400">{cropState.panY > 0 ? `+${cropState.panY}` : cropState.panY}%</span>
                </div>
                <input
                  type="range"
                  min="-50"
                  max="50"
                  step="1"
                  value={cropState.panY}
                  onChange={(e) => setCropState({ ...cropState, panY: parseInt(e.target.value, 10) })}
                  className="w-full accent-purple-500 cursor-pointer h-1.5 bg-slate-700 rounded-lg"
                />
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setCropState({ isOpen: false, type: null, imgElement: null, zoom: 1, panX: 0, panY: 0 })}
                className="flex-1 py-2.5 rounded-xl bg-white/5 hover:bg-white/10 text-slate-300 text-xs font-bold transition cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleApplyCrop}
                disabled={!cropPreview?.dataUrl}
                className="flex-1 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 disabled:opacity-40 text-white text-xs font-bold transition cursor-pointer shadow-lg shadow-orange-500/20 flex items-center justify-center gap-1.5"
              >
                <Check className="w-4 h-4" />
                <span>Apply & Crop</span>
              </button>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
